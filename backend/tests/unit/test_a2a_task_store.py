from __future__ import annotations

import pytest

pytest.importorskip("a2a")
pytest.importorskip("sqlalchemy")

from a2a.server.tasks import DatabaseTaskStore

from agent_platform.core.config import Settings
from agent_platform.protocols.a2a.server import _create_task_store, _to_async_sqlalchemy_url


def test_postgres_url_is_converted_to_asyncpg() -> None:
    assert (
        _to_async_sqlalchemy_url("postgresql://u:p@localhost/db")
        == "postgresql+asyncpg://u:p@localhost/db"
    )


@pytest.mark.asyncio
async def test_default_a2a_store_is_database_backed() -> None:
    settings = Settings(
        POSTGRES_URL="postgresql://u:p@localhost/db",
        A2A_TASK_STORE_BACKEND="postgres",
    )
    store, engine = _create_task_store(settings)

    assert isinstance(store, DatabaseTaskStore)
    assert engine is not None
    await engine.dispose()


def test_memory_a2a_store_requires_explicit_unsafe_opt_in() -> None:
    with pytest.raises(ValueError, match="In-memory A2A task storage is disabled"):
        Settings(A2A_TASK_STORE_BACKEND="memory")


def test_memory_a2a_store_can_be_enabled_for_disposable_tests() -> None:
    settings = Settings(
        A2A_TASK_STORE_BACKEND="memory",
        ALLOW_IN_MEMORY_A2A_TASK_STORE=True,
    )
    store, engine = _create_task_store(settings)

    assert store.__class__.__name__ == "InMemoryTaskStore"
    assert engine is None
