from __future__ import annotations

from redis.asyncio import Redis

from agent_platform.domain.models import AgentEvent
from agent_platform.infrastructure.redis.event_store import RedisEventStore
from agent_platform.protocols.a2ui.catalog import A2UICatalogRegistry
from agent_platform.protocols.a2ui.models import A2UI_MIME_TYPE, A2UIMessage


class A2UIService:
    """Validates surface lifecycle and publishes ordered A2UI envelopes."""

    def __init__(
        self,
        *,
        redis: Redis,
        event_store: RedisEventStore,
        catalogs: A2UICatalogRegistry,
    ) -> None:
        self._redis = redis
        self._event_store = event_store
        self._catalogs = catalogs

    async def publish(
        self,
        *,
        thread_id: str,
        run_id: str | None,
        messages: list[A2UIMessage],
    ) -> list[str]:
        event_ids: list[str] = []
        for message in messages:
            await self._validate_and_apply_surface_state(
                thread_id=thread_id,
                message=message,
            )
            event_ids.append(
                await self._event_store.publish(
                    AgentEvent(
                        thread_id=thread_id,
                        run_id=run_id,
                        event_type="a2ui_message",
                        payload={
                            "mime_type": A2UI_MIME_TYPE,
                            "operation": message.operation,
                            "message": message.model_dump(mode="json", exclude_none=True),
                        },
                    )
                )
            )
        return event_ids

    async def validate_action_surface(
        self,
        *,
        thread_id: str,
        surface_id: str,
    ) -> str:
        catalog_id = await self._redis.get(self._surface_key(thread_id, surface_id))
        if not catalog_id:
            raise ValueError(
                f"A2UI surface {surface_id!r} does not exist for thread {thread_id!r}"
            )
        return str(catalog_id)

    async def delete_thread(self, thread_id: str) -> None:
        """Remove renderer surface state belonging to a deleted thread."""
        pattern = f"agent:a2ui:thread:{thread_id}:surface:*:catalog"
        keys = [key async for key in self._redis.scan_iter(match=pattern)]
        if keys:
            await self._redis.delete(*keys)

    async def _validate_and_apply_surface_state(
        self,
        *,
        thread_id: str,
        message: A2UIMessage,
    ) -> None:
        key = self._surface_key(thread_id, message.surface_id)

        if message.createSurface is not None:
            catalog_id = message.createSurface.catalogId
            self._catalogs.get(catalog_id)
            created = await self._redis.set(key, catalog_id, nx=True)
            if not created:
                raise ValueError(
                    f"A2UI surface {message.surface_id!r} already exists; "
                    "delete it before recreating it"
                )
            return

        catalog_id = await self._redis.get(key)
        if not catalog_id:
            raise ValueError(
                f"A2UI surface {message.surface_id!r} must be created before "
                f"{message.operation}"
            )

        if message.updateComponents is not None:
            self._catalogs.validate_component_names(
                catalog_id=str(catalog_id),
                component_names=[
                    component.component
                    for component in message.updateComponents.components
                ],
            )

        if message.deleteSurface is not None:
            await self._redis.delete(key)

    @staticmethod
    def _surface_key(thread_id: str, surface_id: str) -> str:
        return f"agent:a2ui:thread:{thread_id}:surface:{surface_id}:catalog"
