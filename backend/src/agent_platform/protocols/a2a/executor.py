from __future__ import annotations

import asyncio
import json
from collections.abc import Callable
from typing import Any
from uuid import uuid4

from a2a.helpers import (
    get_message_text,
    new_task_from_user_message,
    new_text_message,
    new_text_part,
)
from a2a.server.agent_execution import AgentExecutor, RequestContext
from a2a.server.events import EventQueue
from a2a.server.tasks import TaskUpdater
from a2a.types import TaskState

from agent_platform.application.conversation.submission import submit_idempotent
from agent_platform.bootstrap.container import ApplicationContainer
from agent_platform.domain.models import MessageMode, MessageRequest
from agent_platform.protocols.a2ui.models import A2UI_MIME_TYPE
from agent_platform.security.models import Permission, Principal


class PlatformAgentExecutor(AgentExecutor):
    """A2A adapter around the platform conversation coordinator."""

    def __init__(
        self,
        *,
        container_getter: Callable[[], ApplicationContainer],
        default_agent_id: str,
        task_timeout_seconds: float,
    ) -> None:
        self._container_getter = container_getter
        self._default_agent_id = default_agent_id
        self._task_timeout_seconds = task_timeout_seconds

    async def execute(
        self,
        context: RequestContext,
        event_queue: EventQueue,
    ) -> None:
        task = context.current_task or new_task_from_user_message(context.message)
        if context.current_task is None:
            await event_queue.enqueue_event(task)

        updater = TaskUpdater(
            event_queue=event_queue,
            task_id=task.id,
            context_id=task.context_id,
        )
        query = get_message_text(context.message)
        if not query:
            await updater.update_status(
                state=TaskState.TASK_STATE_FAILED,
                message=new_text_message("A2A request contains no text input."),
            )
            return

        await updater.update_status(
            state=TaskState.TASK_STATE_WORKING,
            message=new_text_message("The platform agent is processing the task."),
        )

        container = self._container_getter()
        thread_id = task.context_id or task.id
        a2a_principal = Principal(
            user_id=f"a2a:{thread_id}",
            username="a2a-client",
            display_name="A2A client",
            role="a2a",
            permissions=frozenset({Permission.PLAYGROUND_USE}),
            auth_source="a2a",
        )
        if await container.thread_access.get(thread_id) is None:
            await container.thread_access.create(
                principal=a2a_principal,
                agent_id=self._default_agent_id,
                agent_version=(
                    await container.agent_provider.get(self._default_agent_id, None)
                ).definition.version,
                thread_id=thread_id,
            )
        await container.thread_access.require_write(thread_id, a2a_principal)
        client_message_id = str(getattr(context.message, "message_id", None) or uuid4())
        cursor = await container.event_store.latest_id(thread_id)
        await submit_idempotent(
            thread_id=thread_id,
            request=MessageRequest(
                content=query,
                mode=MessageMode.ANSWER_SEPARATELY,
                agent_id=self._default_agent_id,
                client_message_id=client_message_id,
            ),
            coordinator=container.coordinator,
            message_store=container.message_store,
            event_store=container.event_store,
        )

        try:
            async with asyncio.timeout(self._task_timeout_seconds):
                await self._forward_platform_events(
                    container=container,
                    updater=updater,
                    thread_id=thread_id,
                    client_message_id=client_message_id,
                    cursor=cursor,
                )
        except TimeoutError:
            await updater.update_status(
                state=TaskState.TASK_STATE_FAILED,
                message=new_text_message("A2A task timed out."),
            )

    async def _forward_platform_events(
        self,
        *,
        container: ApplicationContainer,
        updater: TaskUpdater,
        thread_id: str,
        client_message_id: str,
        cursor: str,
    ) -> None:
        tracked_run_id: str | None = None
        text_parts: list[str] = []
        a2ui_messages: list[dict[str, Any]] = []

        async for _, fields in container.event_store.stream(
            thread_id=thread_id,
            last_event_id=cursor,
            block_ms=15_000,
        ):
            if not fields:
                continue
            event = container.event_store.decode(fields)
            if event.event_type == "run_started" and (
                event.payload.get("client_message_id") == client_message_id
            ):
                tracked_run_id = event.run_id
                continue
            if event.event_type == "a2ui_message" and (
                tracked_run_id is None or event.run_id == tracked_run_id
            ):
                message = event.payload.get("message")
                if isinstance(message, dict):
                    a2ui_messages.append(message)
                continue
            if tracked_run_id is None or event.run_id != tracked_run_id:
                continue

            if event.event_type == "message_chunk":
                content = event.payload.get("content")
                if isinstance(content, str):
                    text_parts.append(content)
                continue

            if event.event_type == "run_failed":
                await updater.update_status(
                    state=TaskState.TASK_STATE_FAILED,
                    message=new_text_message(
                        str(event.payload.get("message", "Agent execution failed."))
                    ),
                )
                return

            if event.event_type == "run_cancelled":
                await updater.update_status(
                    state=TaskState.TASK_STATE_CANCELED,
                    message=new_text_message("Task was cancelled."),
                )
                return

            if event.event_type == "run_completed":
                final_text = "".join(text_parts).strip() or "Task completed without text output."
                await updater.add_artifact(
                    parts=[new_text_part(text=final_text, media_type="text/plain")]
                )
                for a2ui_message in a2ui_messages:
                    await updater.add_artifact(
                        parts=[
                            new_text_part(
                                text=json.dumps(
                                    a2ui_message,
                                    ensure_ascii=False,
                                ),
                                media_type=A2UI_MIME_TYPE,
                            )
                        ]
                    )
                await updater.update_status(
                    state=TaskState.TASK_STATE_COMPLETED,
                    message=new_text_message("Task completed."),
                )
                return

    async def cancel(
        self,
        context: RequestContext,
        event_queue: EventQueue,
    ) -> None:
        task = context.current_task
        if task is None:
            return
        container = self._container_getter()
        await container.coordinator.cancel(thread_id=task.context_id or task.id)
        updater = TaskUpdater(
            event_queue=event_queue,
            task_id=task.id,
            context_id=task.context_id,
        )
        await updater.update_status(
            state=TaskState.TASK_STATE_CANCELED,
            message=new_text_message("Cancellation requested."),
        )
