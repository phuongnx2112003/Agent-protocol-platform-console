from __future__ import annotations

import asyncio
import logging
import os
import socket
import time
from copy import deepcopy
from dataclasses import dataclass, field
from typing import Any
from uuid import uuid4

from deepagents.backends.utils import create_file_data
from langchain_core.messages import HumanMessage
from langgraph.errors import GraphDrained
from langgraph.runtime import RunControl
from langgraph.types import Command

from agent_platform.application.agents.definitions import AgentDefinition
from agent_platform.application.agents.provider import AgentProvider
from agent_platform.application.agents.runtime_types import ResolvedAgent
from agent_platform.application.conversation.failed_turn_store import FailedTurnStore
from agent_platform.application.conversation.interrupt_store import InterruptStore
from agent_platform.application.conversation.run_store import AgentRunStore
from agent_platform.core.config import Settings
from agent_platform.core.errors import AgentDefinitionNotFoundError
from agent_platform.domain.models import (
    ActiveRun,
    AgentEvent,
    PendingTurn,
    RunDispatchRequest,
    RunStatus,
    SteeringCommand,
    SteeringMode,
    utc_now_iso,
)
from agent_platform.infrastructure.redis.event_store import RedisEventStore
from agent_platform.infrastructure.redis.run_repository import RedisRunRepository
from agent_platform.observability.metrics import (
    ACTIVE_AGENT_RUNS,
    AGENT_RUN_DURATION,
    AGENT_RUNS,
)
from agent_platform.runtime.json_utils import json_safe
from agent_platform.runtime.streaming import normalize_stream_item

logger = logging.getLogger(__name__)
RunnableConfig = dict[str, Any]
EXTERNAL_DISPATCH_OWNER = "external-dispatch"


@dataclass(slots=True)
class LocalExecution:
    thread_id: str
    checkpoint_thread_id: str
    current_run_id: str
    current_base_config: RunnableConfig
    resolved_agent: ResolvedAgent
    task: asyncio.Task[None] | None = None
    control: RunControl = field(default_factory=RunControl)
    steering_queue: asyncio.Queue[SteeringCommand] = field(
        default_factory=lambda: asyncio.Queue(maxsize=1)
    )
    drain_requested: bool = False


class WorkerRuntime:
    """Runs one foreground execution per external conversation thread."""

    def __init__(
        self,
        *,
        agent_provider: AgentProvider,
        repository: RedisRunRepository,
        event_store: RedisEventStore,
        settings: Settings,
        run_store: AgentRunStore | None = None,
        interrupt_store: InterruptStore | None = None,
        failed_turn_store: FailedTurnStore | None = None,
    ) -> None:
        self._agent_provider = agent_provider
        self._repository = repository
        self._event_store = event_store
        self._settings = settings
        self._run_store = run_store
        self._interrupt_store = interrupt_store
        self._failed_turn_store = failed_turn_store
        self.owner_id = f"{socket.gethostname()}:{os.getpid()}:{uuid4().hex[:8]}"
        self._executions: dict[str, LocalExecution] = {}
        self._registry_lock = asyncio.Lock()
        self._background_tasks: list[asyncio.Task[None]] = []
        self._stopping = asyncio.Event()

    @property
    def _dispatches_externally(self) -> bool:
        return self._settings.worker_mode == "external" and self._settings.runtime_role == "api"

    async def start(self) -> None:
        await self._repository.set_worker_heartbeat(
            self.owner_id, self._settings.worker_ttl_seconds
        )
        self._background_tasks = [
            asyncio.create_task(self._heartbeat_loop(), name=f"heartbeat:{self.owner_id}"),
            asyncio.create_task(self._command_loop(), name=f"commands:{self.owner_id}"),
        ]
        if self._settings.worker_mode == "external" and self._settings.runtime_role == "worker":
            self._background_tasks.append(
                asyncio.create_task(self._run_dispatch_loop(), name=f"run-dispatch:{self.owner_id}")
            )
        if self._run_store is not None:
            self._background_tasks.append(
                asyncio.create_task(self._recovery_loop(), name=f"recovery:{self.owner_id}")
            )

    async def stop(self) -> None:
        self._stopping.set()
        async with self._registry_lock:
            execution_tasks = [
                execution.task
                for execution in self._executions.values()
                if execution.task is not None and not execution.task.done()
            ]
        for task in [*execution_tasks, *self._background_tasks]:
            task.cancel()
        await asyncio.gather(*execution_tasks, *self._background_tasks, return_exceptions=True)

    def health(self) -> dict[str, object]:
        tasks = {
            task.get_name(): {
                "done": task.done(),
                "failed": task.done() and not task.cancelled() and task.exception() is not None,
            }
            for task in self._background_tasks
        }
        return {
            "owner_id": self.owner_id,
            "stopping": self._stopping.is_set(),
            "executions": len(self._executions),
            "background_tasks": tasks,
        }

    async def start_thread(
        self,
        *,
        thread_id: str,
        turn: PendingTurn,
        run_id: str | None = None,
    ) -> str:
        if self._dispatches_externally:
            return await self._dispatch_thread(thread_id=thread_id, turn=turn, run_id=run_id)
        async with self._registry_lock:
            existing = self._executions.get(thread_id)
            if existing and existing.task and not existing.task.done():
                raise RuntimeError(f"Thread {thread_id!r} is already running on this worker")

            resolved = await self._agent_provider.get(turn.agent_id, turn.agent_version)
            checkpoint_thread_id = self._checkpoint_thread_id(
                thread_id, resolved.definition.agent_id, resolved.definition.version
            )
            base_config = await self._ensure_base_config(
                resolved.graph, checkpoint_thread_id, resolved.definition
            )
            run_id = run_id or str(uuid4())
            execution = LocalExecution(
                thread_id=thread_id,
                checkpoint_thread_id=checkpoint_thread_id,
                current_run_id=run_id,
                current_base_config=base_config,
                resolved_agent=resolved,
            )
            await self._set_active(execution=execution, run_id=run_id, status=RunStatus.STARTING)
            task = asyncio.create_task(
                self._run_loop(
                    execution=execution,
                    initial_turn=turn,
                    initial_run_id=run_id,
                    initial_start_config=base_config,
                    initial_base_config=base_config,
                ),
                name=f"deep-agent:{thread_id}:{run_id}",
            )
            execution.task = task
            self._executions[thread_id] = execution
            return run_id

    async def _dispatch_thread(
        self, *, thread_id: str, turn: PendingTurn, run_id: str | None
    ) -> str:
        resolved = await self._agent_provider.get(turn.agent_id, turn.agent_version)
        dispatched_run_id = run_id or str(uuid4())
        checkpoint_thread_id = self._checkpoint_thread_id(
            thread_id, resolved.definition.agent_id, resolved.definition.version
        )
        active = ActiveRun(
            thread_id=thread_id,
            checkpoint_thread_id=checkpoint_thread_id,
            run_id=dispatched_run_id,
            owner_id=EXTERNAL_DISPATCH_OWNER,
            agent_id=resolved.definition.agent_id,
            agent_version=resolved.definition.version,
            status=RunStatus.STARTING,
            started_at=utc_now_iso(),
        )
        await self._repository.set_active(active)
        if self._run_store is not None:
            await self._run_store.create(active)
        await self._repository.enqueue_run_request(
            RunDispatchRequest(run_id=dispatched_run_id, thread_id=thread_id, turn=turn)
        )
        await self._publish(
            thread_id,
            dispatched_run_id,
            "run_queued",
            {"owner_id": EXTERNAL_DISPATCH_OWNER, "client_message_id": turn.client_message_id},
        )
        return dispatched_run_id

    async def _run_dispatch_loop(self) -> None:
        await self._repository.ensure_run_consumer_group()
        while not self._stopping.is_set():
            try:
                claimed = await self._repository.claim_expired_run_requests(
                    consumer=self.owner_id,
                    min_idle_ms=self._settings.worker_ttl_seconds * 1_000,
                )
                requests = claimed or await self._repository.read_run_requests(
                    consumer=self.owner_id,
                    block_ms=self._settings.command_block_ms,
                )
                for stream_id, request in requests:
                    try:
                        await self._start_dispatched_run(request)
                    except Exception as exc:
                        await self._fail_dispatched_run(request, exc)
                    finally:
                        # The terminal failure is recorded before ACK. Retrying an
                        # invalid dispatch forever would otherwise pin the
                        # consumer group's pending-entry list indefinitely.
                        await self._repository.ack_run_request(stream_id)
            except asyncio.CancelledError:
                raise
            except Exception:
                logger.exception("Run dispatch loop failed")
                await asyncio.sleep(1.0)

    async def _start_dispatched_run(self, request: RunDispatchRequest) -> None:
        """Wait briefly for a dynamic-definition revision to reach this worker."""
        for attempt in range(10):
            try:
                await self.start_thread(
                    thread_id=request.thread_id,
                    turn=request.turn,
                    run_id=request.run_id,
                )
                return
            except AgentDefinitionNotFoundError:
                if attempt == 9:
                    raise
                await asyncio.sleep(0.5)

    async def _run_loop(
        self,
        *,
        execution: LocalExecution,
        initial_turn: PendingTurn,
        initial_run_id: str,
        initial_start_config: RunnableConfig,
        initial_base_config: RunnableConfig,
    ) -> None:
        current_turn = initial_turn
        current_run_id = initial_run_id
        start_config = initial_start_config
        base_config = initial_base_config

        try:
            while not self._stopping.is_set():
                execution.current_run_id = current_run_id
                execution.current_base_config = base_config
                execution.control = RunControl()
                execution.drain_requested = False
                self._drain_stale_commands(execution)

                await self._set_active(
                    execution=execution, run_id=current_run_id, status=RunStatus.RUNNING
                )
                await self._publish(
                    execution.thread_id,
                    current_run_id,
                    "run_started",
                    {
                        "content": current_turn.content,
                        "client_message_id": current_turn.client_message_id,
                        "owner_id": self.owner_id,
                        "agent_id": execution.resolved_agent.definition.agent_id,
                        "agent_version": execution.resolved_agent.definition.version,
                    },
                )

                outcome = await self._execute_once(
                    execution=execution,
                    run_id=current_run_id,
                    turn=current_turn,
                    start_config=start_config,
                )
                command = await self._take_command(execution, wait=outcome == "drained")

                if command is not None:
                    transition = await self._apply_command(
                        execution=execution,
                        command=command,
                        old_run_id=current_run_id,
                        base_config=base_config,
                    )
                    if transition is None:
                        return
                    current_turn, start_config, base_config = transition
                    current_run_id = str(uuid4())
                    continue

                if outcome == "interrupted":
                    return

                if outcome == "completed":
                    await self._clear_failed_turn(execution.thread_id)
                    await self._repository.set_queue_status(execution.thread_id, "idle")
                    pending = await self._dequeue_or_mark_idle(
                        thread_id=execution.thread_id, run_id=current_run_id
                    )
                    if pending is None:
                        return
                    latest = await execution.resolved_agent.graph.aget_state(
                        self._thread_config(execution.checkpoint_thread_id)
                    )
                    current_turn = pending
                    start_config = latest.config
                    base_config = latest.config
                    current_run_id = str(uuid4())
                    continue

                if outcome == "drained":
                    await self._publish(
                        execution.thread_id,
                        current_run_id,
                        "run_failed",
                        {
                            "code": "DRAIN_WITHOUT_COMMAND",
                            "message": "The run drained but no steering command was available.",
                        },
                    )
                await self._record_failed_turn(
                    thread_id=execution.thread_id,
                    run_id=current_run_id,
                    turn=current_turn,
                )
                await self._repository.set_queue_status(execution.thread_id, "blocked")
                if await self._repository.pending_count(execution.thread_id):
                    await self._repository.set_queue_status(execution.thread_id, "blocked")
                    await self._publish(
                        execution.thread_id,
                        current_run_id,
                        "queue_blocked",
                        {
                            "reason": "run_failed",
                            "queued_messages": await self._repository.pending_count(
                                execution.thread_id
                            ),
                        },
                    )
                return
        except asyncio.CancelledError:
            await self._publish(
                execution.thread_id,
                current_run_id,
                "run_cancelled",
                {"reason": "worker_shutdown"},
            )
            raise
        finally:
            await self._repository.clear_active_if_run(
                thread_id=execution.thread_id, run_id=execution.current_run_id
            )
            async with self._registry_lock:
                if self._executions.get(execution.thread_id) is execution:
                    self._executions.pop(execution.thread_id, None)

    async def _execute_once(
        self,
        *,
        execution: LocalExecution,
        run_id: str,
        turn: PendingTurn,
        start_config: RunnableConfig,
    ) -> str:
        resume_value = (turn.context or {}).get("__a2ui_resume__")
        input_state: Any
        if resume_value is not None:
            input_state = Command(resume=resume_value)
        else:
            input_state = {"messages": [HumanMessage(content=turn.content, id=turn.message_id)]}
        run_config = self._with_run_metadata(
            start_config,
            external_thread_id=execution.thread_id,
            run_id=run_id,
            agent_id=execution.resolved_agent.definition.agent_id,
            agent_version=execution.resolved_agent.definition.version,
        )
        agent_id = execution.resolved_agent.definition.agent_id
        started_at = time.perf_counter()
        outcome = "failed"
        ACTIVE_AGENT_RUNS.inc()
        try:
            async for item in execution.resolved_agent.graph.astream(
                input_state,
                config=run_config,
                stream_mode=["messages", "updates"],
                version="v2",
                control=execution.control,
                context=turn.context or None,
            ):
                if isinstance(item, dict):
                    stream_data = item.get("data")
                    if isinstance(stream_data, dict) and "__interrupt__" in stream_data:
                        interrupt_value = stream_data["__interrupt__"]
                        outcome = "interrupted"
                        await self._repository.update_active_status(
                            thread_id=execution.thread_id,
                            run_id=run_id,
                            status=RunStatus.INTERRUPTED,
                        )
                        if self._run_store is not None:
                            await self._run_store.update_status(run_id, RunStatus.INTERRUPTED)
                        if self._interrupt_store is not None:
                            await self._interrupt_store.create(
                                thread_id=execution.thread_id,
                                run_id=run_id,
                                value=json_safe(interrupt_value),
                            )
                        await self._publish(
                            execution.thread_id,
                            run_id,
                            "user_input_requested",
                            {"interrupt": json_safe(interrupt_value)},
                        )
                        return outcome
                for event_type, payload in normalize_stream_item(item):
                    await self._publish(execution.thread_id, run_id, event_type, payload)

            outcome = "completed"
            if self._run_store is not None:
                await self._run_store.update_status(run_id, RunStatus.COMPLETED)
            await self._publish(execution.thread_id, run_id, "run_completed", {})
            return outcome
        except GraphDrained as exc:
            outcome = "drained"
            await self._repository.update_active_status(
                thread_id=execution.thread_id, run_id=run_id, status=RunStatus.DRAINED
            )
            if self._run_store is not None:
                await self._run_store.update_status(run_id, RunStatus.DRAINED)
            await self._publish(execution.thread_id, run_id, "run_drained", {"reason": exc.reason})
            return outcome
        except asyncio.CancelledError:
            outcome = "cancelled"
            if self._run_store is not None:
                await self._run_store.update_status(run_id, RunStatus.CANCELLED)
            raise
        except Exception as exc:
            logger.exception(
                "Agent run failed",
                extra={
                    "action": "agent.run",
                    "resource_type": "agent_run",
                    "resource_id": run_id,
                    "thread_id": execution.thread_id,
                    "agent_id": agent_id,
                    "outcome": "failed",
                },
            )
            await self._publish(
                execution.thread_id,
                run_id,
                "run_failed",
                {"error_type": type(exc).__name__, "message": str(exc)},
            )
            if self._run_store is not None:
                await self._run_store.update_status(
                    run_id, RunStatus.FAILED, failure_detail=str(exc)
                )
            return outcome
        finally:
            ACTIVE_AGENT_RUNS.dec()
            AGENT_RUNS.labels(agent_id=agent_id, outcome=outcome).inc()
            AGENT_RUN_DURATION.labels(agent_id=agent_id, outcome=outcome).observe(
                time.perf_counter() - started_at
            )

    async def _fail_dispatched_run(self, request: RunDispatchRequest, exc: Exception) -> None:
        """Turn a dispatch/setup error into an observable terminal run state."""
        logger.exception("External run dispatch failed", exc_info=exc)
        await self._repository.set_queue_status(request.thread_id, "blocked")
        await self._repository.clear_active_if_run(
            thread_id=request.thread_id,
            run_id=request.run_id,
        )
        if self._run_store is not None:
            await self._run_store.update_status(
                request.run_id,
                RunStatus.FAILED,
                failure_detail=str(exc),
            )
        await self._record_failed_turn(
            thread_id=request.thread_id,
            run_id=request.run_id,
            turn=request.turn,
            failure_code=type(exc).__name__,
            failure_detail=str(exc),
        )
        await self._publish(
            request.thread_id,
            request.run_id,
            "run_failed",
            {"error_type": type(exc).__name__, "message": str(exc), "stage": "dispatch"},
        )
        await self._publish(
            request.thread_id,
            request.run_id,
            "queue_blocked",
            {
                "reason": "dispatch_failed",
                "queued_messages": await self._repository.pending_count(request.thread_id),
            },
        )

    async def _record_failed_turn(
        self,
        *,
        thread_id: str,
        run_id: str,
        turn: PendingTurn,
        failure_code: str | None = None,
        failure_detail: str | None = None,
    ) -> None:
        await self._repository.set_failed_turn(thread_id, turn)
        if self._failed_turn_store is not None:
            await self._failed_turn_store.record(
                thread_id=thread_id,
                run_id=run_id,
                turn=turn,
                failure_code=failure_code,
                failure_detail=failure_detail,
            )

    async def _clear_failed_turn(self, thread_id: str) -> None:
        await self._repository.clear_failed_turn(thread_id)
        if self._failed_turn_store is not None:
            await self._failed_turn_store.clear(thread_id=thread_id)

    async def _apply_command(
        self,
        *,
        execution: LocalExecution,
        command: SteeringCommand,
        old_run_id: str,
        base_config: RunnableConfig,
    ) -> tuple[PendingTurn, RunnableConfig, RunnableConfig] | None:
        if command.mode == SteeringMode.CANCEL:
            await self._publish(
                execution.thread_id,
                old_run_id,
                "run_cancelled",
                {"reason": "user_cancelled", "command_id": command.command_id},
            )
            return None

        if not command.content or not command.client_message_id:
            await self._publish(
                execution.thread_id,
                old_run_id,
                "command_rejected",
                {"command_id": command.command_id, "reason": "missing_content"},
            )
            return None

        definition = execution.resolved_agent.definition
        turn = PendingTurn(
            content=command.content,
            client_message_id=command.client_message_id,
            agent_id=definition.agent_id,
            agent_version=definition.version,
            context=dict(command.context),
        )

        if command.mode == SteeringMode.MERGE_CURRENT:
            latest = await execution.resolved_agent.graph.aget_state(
                self._thread_config(execution.checkpoint_thread_id)
            )
            await self._publish(
                execution.thread_id,
                old_run_id,
                "command_applied",
                {
                    "command_id": command.command_id,
                    "mode": command.mode.value,
                    "behavior": "fork_from_drained_checkpoint",
                },
            )
            return turn, latest.config, latest.config

        if command.mode == SteeringMode.LATEST_ONLY:
            await self._publish(
                execution.thread_id,
                old_run_id,
                "command_applied",
                {
                    "command_id": command.command_id,
                    "mode": command.mode.value,
                    "behavior": "fork_from_pre_run_checkpoint",
                },
            )
            return turn, base_config, base_config

        raise RuntimeError(f"Unsupported steering mode: {command.mode}")

    async def _take_command(
        self, execution: LocalExecution, *, wait: bool
    ) -> SteeringCommand | None:
        try:
            if wait:
                return await asyncio.wait_for(execution.steering_queue.get(), timeout=5.0)
            return execution.steering_queue.get_nowait()
        except (asyncio.QueueEmpty, TimeoutError):
            return None

    async def _command_loop(self) -> None:
        last_id = "0-0"
        while not self._stopping.is_set():
            try:
                last_id, commands = await self._repository.read_commands(
                    owner_id=self.owner_id,
                    last_id=last_id,
                    block_ms=self._settings.command_block_ms,
                )
                for command in commands:
                    await self._handle_command(command)
            except asyncio.CancelledError:
                raise
            except Exception:
                logger.exception("Worker command loop failed")
                await asyncio.sleep(1.0)

    async def _handle_command(self, command: SteeringCommand) -> None:
        async with self._registry_lock:
            execution = self._executions.get(command.thread_id)
        if execution is None:
            await self._publish(
                command.thread_id,
                command.target_run_id,
                "command_rejected",
                {"command_id": command.command_id, "reason": "execution_not_owned_by_worker"},
            )
            return
        if execution.current_run_id != command.target_run_id:
            await self._publish(
                command.thread_id,
                command.target_run_id,
                "command_rejected",
                {
                    "command_id": command.command_id,
                    "reason": "stale_run_id",
                    "active_run_id": execution.current_run_id,
                },
            )
            return
        if execution.drain_requested or not execution.steering_queue.empty():
            await self._publish(
                command.thread_id,
                command.target_run_id,
                "command_rejected",
                {"command_id": command.command_id, "reason": "run_already_draining"},
            )
            return

        execution.steering_queue.put_nowait(command)
        execution.drain_requested = True
        execution.control.request_drain(f"user_{command.mode.value}:{command.command_id}")
        await self._repository.update_active_status(
            thread_id=command.thread_id,
            run_id=command.target_run_id,
            status="drain_requested",
        )
        await self._publish(
            command.thread_id,
            command.target_run_id,
            "drain_requested",
            {"command_id": command.command_id, "mode": command.mode.value},
        )

    async def _dequeue_or_mark_idle(self, *, thread_id: str, run_id: str) -> PendingTurn | None:
        token = uuid4().hex
        async with self._repository.thread_start_lock(
            thread_id=thread_id,
            token=token,
            ttl_seconds=self._settings.thread_start_lock_seconds,
        ) as acquired:
            if not acquired:
                raise RuntimeError(f"Could not acquire transition lock for {thread_id!r}")
            pending = await self._repository.dequeue_turn(thread_id)
            if pending is not None:
                return pending
            await self._repository.clear_active_if_run(thread_id=thread_id, run_id=run_id)
            await self._publish(thread_id, run_id, "thread_idle", {})
            return None

    async def _heartbeat_loop(self) -> None:
        while not self._stopping.is_set():
            await self._repository.set_worker_heartbeat(
                self.owner_id, self._settings.worker_ttl_seconds
            )
            if self._run_store is not None:
                async with self._registry_lock:
                    run_ids = [
                        execution.current_run_id
                        for execution in self._executions.values()
                        if execution.task is not None and not execution.task.done()
                    ]
                await self._run_store.touch(self.owner_id, run_ids)
            await asyncio.sleep(self._settings.worker_heartbeat_seconds)

    async def _recovery_loop(self) -> None:
        assert self._run_store is not None
        while not self._stopping.is_set():
            try:
                orphaned = await self._run_store.mark_expired_orphans(
                    lease_seconds=self._settings.worker_ttl_seconds
                )
                if orphaned:
                    logger.warning(
                        "Marked expired agent runs as orphaned", extra={"count": orphaned}
                    )
            except asyncio.CancelledError:
                raise
            except Exception:
                logger.exception("Worker recovery loop failed")
            await asyncio.sleep(self._settings.worker_heartbeat_seconds)

    async def _ensure_base_config(
        self,
        graph: Any,
        checkpoint_thread_id: str,
        definition: AgentDefinition,
    ) -> RunnableConfig:
        bare = self._thread_config(checkpoint_thread_id)
        snapshot = await graph.aget_state(bare)
        if snapshot.config.get("configurable", {}).get("checkpoint_id"):
            return snapshot.config

        initial_state: dict[str, Any] = {"messages": []}
        if definition.seed_files:
            files: dict[str, Any] = {}
            root = self._settings.agent_assets_root.resolve()
            for seed in definition.seed_files:
                source = (root / seed.source_path).resolve()
                source.relative_to(root)
                files[seed.virtual_path] = create_file_data(source.read_text(encoding="utf-8"))
            initial_state["files"] = files
        return await graph.aupdate_state(bare, initial_state)

    async def _set_active(
        self, *, execution: LocalExecution, run_id: str, status: RunStatus
    ) -> None:
        definition = execution.resolved_agent.definition
        await self._repository.set_active(
            ActiveRun(
                thread_id=execution.thread_id,
                checkpoint_thread_id=execution.checkpoint_thread_id,
                run_id=run_id,
                owner_id=self.owner_id,
                agent_id=definition.agent_id,
                agent_version=definition.version,
                status=status,
                started_at=utc_now_iso(),
            )
        )
        if self._run_store is not None:
            if status == RunStatus.STARTING:
                await self._run_store.create(
                    ActiveRun(
                        thread_id=execution.thread_id,
                        checkpoint_thread_id=execution.checkpoint_thread_id,
                        run_id=run_id,
                        owner_id=self.owner_id,
                        agent_id=definition.agent_id,
                        agent_version=definition.version,
                        status=status,
                        started_at=utc_now_iso(),
                    )
                )
            else:
                await self._run_store.update_status(run_id, status)

    async def _publish(
        self, thread_id: str, run_id: str | None, event_type: str, payload: dict[str, Any]
    ) -> None:
        await self._event_store.publish(
            AgentEvent(
                thread_id=thread_id,
                run_id=run_id,
                event_type=event_type,
                payload=payload,
            )
        )

    @staticmethod
    def _thread_config(checkpoint_thread_id: str) -> RunnableConfig:
        return {"configurable": {"thread_id": checkpoint_thread_id}}

    @staticmethod
    def _checkpoint_thread_id(thread_id: str, agent_id: str, version: int) -> str:
        return f"{agent_id}:v{version}:{thread_id}"

    @staticmethod
    def _with_run_metadata(
        config: RunnableConfig,
        *,
        external_thread_id: str,
        run_id: str,
        agent_id: str,
        agent_version: int,
    ) -> RunnableConfig:
        result = deepcopy(config)
        metadata = dict(result.get("metadata", {}))
        metadata.update(
            {
                "external_thread_id": external_thread_id,
                "run_id": run_id,
                "agent_id": agent_id,
                "agent_version": agent_version,
            }
        )
        result["metadata"] = metadata
        return result

    @staticmethod
    def _drain_stale_commands(execution: LocalExecution) -> None:
        while True:
            try:
                execution.steering_queue.get_nowait()
            except asyncio.QueueEmpty:
                return
