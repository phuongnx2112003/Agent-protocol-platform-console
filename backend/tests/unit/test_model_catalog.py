from __future__ import annotations

import pytest

from agent_platform.application.agents.components import ModelRegistry
from agent_platform.application.agents.model_catalog import ModelCatalogService, ProviderWrite
from agent_platform.core.errors import ResourceNotFoundError


class _MissingRecordSession:
    async def __aenter__(self):
        return self

    async def __aexit__(self, *_args):
        return None

    async def get(self, *_args):
        return None


def _missing_record_session():
    return _MissingRecordSession()


@pytest.mark.asyncio
async def test_updating_missing_provider_does_not_create_it() -> None:
    catalog = ModelCatalogService(
        sessions=_missing_record_session,
        registry=ModelRegistry(),
        encryption_secret="test-secret",
    )
    payload = ProviderWrite(
        slug="example",
        name="Example",
        provider_type="openai_compatible",
        base_url="https://example.com/v1",
    )

    with pytest.raises(ResourceNotFoundError, match="does not exist"):
        await catalog.save_provider("missing-id", payload)
