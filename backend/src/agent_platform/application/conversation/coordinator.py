from __future__ import annotations

from uuid import uuid4

from agent_platform.application.agents.provider import AgentProvider
from agent_platform.application.conversation.failed_turn_store import FailedTurnStore
from agent_platform.application.conversation.policy import MessagePolicyResolver
from agent_platform.core.config import Settings
from agent_platform.core.errors import (
    AgentMismatchError,
    ResourceConflictError,
    StaleRunError,
    ThreadStartBusyError,
)
from agent_platform.domain.models import (
    AgentEvent,
    AgentRef,
    CancelResponse,
    MessageMode,
    MessageRequest,
    MessageResponse,
    PendingTurn,
    SteeringCommand,
    SteeringMode,
)
from agent_platform.infrastructure.redis.event_store import RedisEventStore
from agent_platform.infrastructure.redis.run_repository import RedisRunRepository
from agent_platform.runtime.worker import EXTERNAL_DISPATCH_OWNER, WorkerRuntime


class ConversationCoordinator:
    def __init__(
        self,
        *,
        repository: RedisRunRepository,
        event_store: RedisEventStore,
        worker: WorkerRuntime,
        agent_provider: AgentProvider,
        policy: MessagePolicyResolver,
        settings: Settings,
        failed_turn_store: FailedTurnStore | None = None,
    ) -> None:
        self._repository = repository
        self._event_store = event_store
        self._worker = worker
        self._agent_provider = agent_provider
        self._policy = policy
        self._settings = settings
        self._failed_turn_store = failed_turn_store

    async def submit(self, *, thread_id: str, request: MessageRequest) -> MessageResponse:
        active = await self._get_live_active(thread_id)
        queue_status = await self._repository.get_queue_status(thread_id)
        if active is None and queue_status == "blocked":
            raise ResourceConflictError(
                "The thread queue is blocked after a failed run; "
                "resolve it before submitting more messages"
            )
        decision = self._policy.resolve(
            requested_mode=request.mode,
            content=request.content,
            has_active_run=active is not None,
        )

        if active is None:
            binding = await self._repository.get_thread_agent_binding(thread_id)
            if binding is not None:
                self._validate_agent_binding(
                    binding.agent_id,
                    binding.version,
                    request,
                )
                definition = (
                    await self._agent_provider.get(
                        binding.agent_id,
                        binding.version,
                    )
                ).definition
            else:
                definition = (
                    await self._agent_provider.get(
                        request.agent_id or self._settings.default_agent_id,
                        request.agent_version,
                    )
                ).definition

            agent_ref = AgentRef(
                agent_id=definition.agent_id,
                version=definition.version,
            )
            run_id = await self._start_new_thread(
                thread_id=thread_id,
                request=request,
                agent=agent_ref,
            )
            return MessageResponse(
                thread_id=thread_id,
                client_message_id=request.client_message_id,
                requested_mode=request.mode,
                resolved_mode=decision.mode,
                action="run_started",
                agent=agent_ref,
                active_run_id=run_id,
            )

        self._validate_agent_binding(active.agent_id, active.agent_version, request)
        agent_ref = AgentRef(agent_id=active.agent_id, version=active.agent_version)
        if request.target_run_id and request.target_run_id != active.run_id:
            raise StaleRunError(
                f"target_run_id={request.target_run_id!r} is stale; active={active.run_id!r}"
            )

        if active.owner_id == EXTERNAL_DISPATCH_OWNER:
            turn = PendingTurn(
                content=request.content,
                client_message_id=request.client_message_id,
                agent_id=agent_ref.agent_id,
                agent_version=agent_ref.version,
                context=dict(request.context),
            )
            await self._repository.enqueue_turn(thread_id, turn)
            await self._event_store.publish(
                AgentEvent(
                    thread_id=thread_id,
                    run_id=active.run_id,
                    event_type="message_queued",
                    payload={
                        "client_message_id": request.client_message_id,
                        "mode": MessageMode.ANSWER_SEPARATELY.value,
                        "reason": "awaiting_external_worker_claim",
                    },
                )
            )
            return MessageResponse(
                thread_id=thread_id,
                client_message_id=request.client_message_id,
                requested_mode=request.mode,
                resolved_mode=MessageMode.ANSWER_SEPARATELY,
                action="queued_for_worker_claim",
                agent=agent_ref,
                active_run_id=active.run_id,
            )

        if decision.mode == MessageMode.ANSWER_SEPARATELY:
            lock_token = uuid4().hex
            async with self._repository.thread_start_lock(
                thread_id=thread_id,
                token=lock_token,
                ttl_seconds=self._settings.thread_start_lock_seconds,
            ) as acquired:
                if not acquired:
                    raise ThreadStartBusyError(f"Could not acquire queue lock for {thread_id!r}")
                active = await self._get_live_active(thread_id)
                turn = PendingTurn(
                    content=request.content,
                    client_message_id=request.client_message_id,
                    agent_id=agent_ref.agent_id,
                    agent_version=agent_ref.version,
                    context=dict(request.context),
                )
                if active is None:
                    run_id = await self._worker.start_thread(thread_id=thread_id, turn=turn)
                    return MessageResponse(
                        thread_id=thread_id,
                        client_message_id=request.client_message_id,
                        requested_mode=request.mode,
                        resolved_mode=decision.mode,
                        action="run_started_after_completion_race",
                        agent=agent_ref,
                        active_run_id=run_id,
                    )
                await self._repository.enqueue_turn(thread_id, turn)

            await self._event_store.publish(
                AgentEvent(
                    thread_id=thread_id,
                    run_id=active.run_id,
                    event_type="message_queued",
                    payload={
                        "client_message_id": request.client_message_id,
                        "mode": decision.mode.value,
                    },
                )
            )
            return MessageResponse(
                thread_id=thread_id,
                client_message_id=request.client_message_id,
                requested_mode=request.mode,
                resolved_mode=decision.mode,
                action="queued_for_separate_answer",
                agent=agent_ref,
                active_run_id=active.run_id,
            )

        steering_mode = (
            SteeringMode.MERGE_CURRENT
            if decision.mode == MessageMode.MERGE_CURRENT
            else SteeringMode.LATEST_ONLY
        )
        if steering_mode == SteeringMode.LATEST_ONLY:
            await self._repository.clear_pending_turns(thread_id)

        command = SteeringCommand(
            thread_id=thread_id,
            target_run_id=active.run_id,
            mode=steering_mode,
            content=request.content,
            client_message_id=request.client_message_id,
            context=dict(request.context),
        )
        await self._event_store.publish(
            AgentEvent(
                thread_id=thread_id,
                run_id=active.run_id,
                event_type="user_message",
                payload={
                    "content": request.content,
                    "client_message_id": request.client_message_id,
                },
            )
        )
        await self._repository.send_command(active.owner_id, command)
        await self._event_store.publish(
            AgentEvent(
                thread_id=thread_id,
                run_id=active.run_id,
                event_type="command_accepted",
                payload={
                    "command_id": command.command_id,
                    "mode": command.mode.value,
                    "client_message_id": request.client_message_id,
                },
            )
        )
        return MessageResponse(
            thread_id=thread_id,
            client_message_id=request.client_message_id,
            requested_mode=request.mode,
            resolved_mode=decision.mode,
            action="steering_command_accepted",
            agent=agent_ref,
            active_run_id=active.run_id,
            command_id=command.command_id,
        )

    async def cancel(self, *, thread_id: str) -> CancelResponse:
        active = await self._get_live_active(thread_id)
        if active is None:
            if await self._repository.get_queue_status(thread_id) == "blocked":
                await self._repository.set_queue_status(thread_id, "idle")
            return CancelResponse(thread_id=thread_id, action="no_active_run")
        await self._repository.clear_pending_turns(thread_id)
        await self._repository.set_queue_status(thread_id, "idle")
        command = SteeringCommand(
            thread_id=thread_id,
            target_run_id=active.run_id,
            mode=SteeringMode.CANCEL,
        )
        await self._repository.send_command(active.owner_id, command)
        return CancelResponse(
            thread_id=thread_id,
            action="cancel_requested",
            active_run_id=active.run_id,
            command_id=command.command_id,
        )

    async def queue_action(self, *, thread_id: str, action: str) -> dict[str, object]:
        token = uuid4().hex
        async with self._repository.thread_start_lock(
            thread_id=thread_id,
            token=token,
            ttl_seconds=self._settings.thread_start_lock_seconds,
        ) as acquired:
            if not acquired:
                raise ThreadStartBusyError(f"Could not acquire queue lock for {thread_id!r}")
            if action == "cancel_pending":
                await self._repository.clear_pending_turns(thread_id)
                await self._repository.clear_failed_turn(thread_id)
                if self._failed_turn_store is not None:
                    await self._failed_turn_store.clear(thread_id=thread_id)
                await self._repository.set_queue_status(thread_id, "idle")
            elif action == "skip_failed":
                await self._repository.clear_failed_turn(thread_id)
                if self._failed_turn_store is not None:
                    await self._failed_turn_store.clear(thread_id=thread_id)
                pending = await self._repository.dequeue_turn(thread_id)
                if pending is not None:
                    await self._repository.set_queue_status(thread_id, "running")
                    run_id = await self._worker.start_thread(thread_id=thread_id, turn=pending)
                    return {
                        "thread_id": thread_id,
                        "action": action,
                        "run_id": run_id,
                        "queue_status": "running",
                    }
                await self._repository.set_queue_status(thread_id, "idle")
            elif action in {"retry_failed", "resume_queue"}:
                active = await self._get_live_active(thread_id)
                if active is None:
                    pending = (
                        await self._failed_turn(thread_id)
                        if action == "retry_failed"
                        else None
                    )
                    if pending is None:
                        pending = await self._repository.dequeue_turn(thread_id)
                    if pending is not None:
                        await self._repository.set_queue_status(thread_id, "running")
                        run_id = await self._worker.start_thread(thread_id=thread_id, turn=pending)
                        return {
                            "thread_id": thread_id,
                            "action": action,
                            "run_id": run_id,
                            "queue_status": "running",
                        }
                else:
                    return {
                        "thread_id": thread_id,
                        "action": action,
                        "queue_status": "running",
                    }
                await self._repository.set_queue_status(thread_id, "idle")
            else:
                raise ValueError(f"Unsupported queue action: {action}")
        return {
            "thread_id": thread_id,
            "action": action,
            "queue_status": await self._repository.get_queue_status(thread_id),
            "queued_messages": await self._repository.pending_count(thread_id),
        }

    async def get_status(self, *, thread_id: str) -> dict[str, object]:
        active = await self._get_live_active(thread_id)
        binding = await self._repository.get_thread_agent_binding(thread_id)
        return {
            "thread_id": thread_id,
            "agent_binding": binding.model_dump(mode="json") if binding else None,
            "active_run": active.model_dump(mode="json") if active else None,
            "queued_messages": await self._repository.pending_count(thread_id),
            "queue_status": await self._repository.get_queue_status(thread_id),
        }

    async def _start_new_thread(
        self,
        *,
        thread_id: str,
        request: MessageRequest,
        agent: AgentRef,
    ) -> str:
        token = uuid4().hex
        async with self._repository.thread_start_lock(
            thread_id=thread_id,
            token=token,
            ttl_seconds=self._settings.thread_start_lock_seconds,
        ) as acquired:
            if not acquired:
                raise ThreadStartBusyError(f"Could not acquire start lock for {thread_id!r}")
            binding = await self._repository.get_thread_agent_binding(thread_id)
            if binding is None:
                created = await self._repository.set_thread_agent_binding(
                    thread_id=thread_id,
                    agent=agent,
                )
                if not created:
                    binding = await self._repository.get_thread_agent_binding(thread_id)
            if binding is not None and binding != agent:
                raise AgentMismatchError(
                    f"Thread is bound to {binding.agent_id}:v{binding.version}; "
                    f"requested {agent.agent_id}:v{agent.version}"
                )

            active = await self._get_live_active(thread_id)
            turn = PendingTurn(
                content=request.content,
                client_message_id=request.client_message_id,
                agent_id=agent.agent_id,
                agent_version=agent.version,
                context=dict(request.context),
            )
            if active is not None:
                self._validate_agent_binding(
                    active.agent_id,
                    active.agent_version,
                    request,
                )
                await self._repository.enqueue_turn(thread_id, turn)
                await self._event_store.publish(
                    AgentEvent(
                        thread_id=thread_id,
                        run_id=active.run_id,
                        event_type="user_message",
                        payload={
                            "content": request.content,
                            "client_message_id": request.client_message_id,
                        },
                    )
                )
                return active.run_id
            await self._event_store.publish(
                AgentEvent(
                    thread_id=thread_id,
                    run_id=None,
                    event_type="user_message",
                    payload={
                        "content": request.content,
                        "client_message_id": request.client_message_id,
                    },
                )
            )
            return await self._worker.start_thread(thread_id=thread_id, turn=turn)

    async def _get_live_active(self, thread_id: str):
        active = await self._repository.get_active(thread_id)
        if active is None:
            return None
        if active.owner_id == EXTERNAL_DISPATCH_OWNER:
            return active
        if await self._repository.is_worker_alive(active.owner_id):
            return active
        await self._repository.clear_active_if_run(thread_id=thread_id, run_id=active.run_id)
        await self._event_store.publish(
            AgentEvent(
                thread_id=thread_id,
                run_id=active.run_id,
                event_type="run_orphaned",
                payload={"owner_id": active.owner_id},
            )
        )
        return None

    async def _failed_turn(self, thread_id: str) -> PendingTurn | None:
        if self._failed_turn_store is not None:
            durable = await self._failed_turn_store.get(thread_id=thread_id)
            if durable is not None:
                return durable
        return await self._repository.get_failed_turn(thread_id)

    @staticmethod
    def _validate_agent_binding(
        active_agent_id: str, active_version: int, request: MessageRequest
    ) -> None:
        if request.agent_id and request.agent_id != active_agent_id:
            raise AgentMismatchError(
                f"Thread is bound to {active_agent_id}:v{active_version}; "
                "create a new thread to switch agents"
            )
        if request.agent_version and request.agent_version != active_version:
            raise AgentMismatchError(
                f"Thread is bound to {active_agent_id}:v{active_version}; "
                f"requested v{request.agent_version}"
            )
