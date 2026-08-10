from __future__ import annotations

import base64
import hashlib
from datetime import UTC, datetime
from typing import Any, Literal
from urllib.parse import urlparse
from uuid import uuid4

import httpx
from cryptography.fernet import Fernet, InvalidToken
from langchain_anthropic import ChatAnthropic
from langchain_google_genai import ChatGoogleGenerativeAI
from langchain_openai import ChatOpenAI
from pydantic import BaseModel, Field
from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from agent_platform.application.agents.components import ModelRegistry
from agent_platform.application.agents.custom_models import ChatOllamaNativeReasoning
from agent_platform.core.errors import ResourceNotFoundError
from agent_platform.security.models import LLMModelRecord, LLMProviderRecord

ProviderType = Literal["openai_compatible", "anthropic", "google_genai", "ollama_native"]


class ProviderWrite(BaseModel):
    slug: str = Field(min_length=2, max_length=80, pattern=r"^[a-z0-9][a-z0-9-]*$")
    name: str = Field(min_length=1, max_length=160)
    provider_type: ProviderType
    base_url: str | None = Field(default=None, max_length=500)
    api_key: str | None = Field(default=None, max_length=20_000)
    clear_api_key: bool = False
    headers: dict[str, str] = Field(default_factory=dict)
    enabled: bool = False


class ProviderResponse(BaseModel):
    id: str
    slug: str
    name: str
    provider_type: ProviderType
    base_url: str | None
    has_api_key: bool
    api_key_hint: str | None
    headers: dict[str, str]
    enabled: bool
    model_count: int = 0
    ready_model_count: int = 0
    created_at: datetime
    updated_at: datetime


class ModelWrite(BaseModel):
    provider_id: str
    registry_name: str = Field(
        min_length=2, max_length=160, pattern=r"^[a-zA-Z0-9][a-zA-Z0-9_.:/-]*$"
    )
    display_name: str = Field(min_length=1, max_length=200)
    model_id: str = Field(min_length=1, max_length=300)
    temperature: float | None = Field(default=None, ge=0, le=2)
    timeout_seconds: float = Field(default=120, gt=0, le=900)
    max_retries: int = Field(default=2, ge=0, le=10)
    enable_thinking: bool = False
    extra: dict[str, Any] = Field(default_factory=dict)
    enabled: bool = True


class ModelResponse(ModelWrite):
    id: str
    provider_slug: str
    provider_name: str
    provider_type: ProviderType
    ready: bool
    created_at: datetime
    updated_at: datetime


class ModelCatalogService:
    def __init__(
        self,
        *,
        sessions: async_sessionmaker[AsyncSession],
        registry: ModelRegistry,
        encryption_secret: str,
    ) -> None:
        key = base64.urlsafe_b64encode(hashlib.sha256(encryption_secret.encode("utf-8")).digest())
        self._cipher = Fernet(key)
        self._sessions = sessions
        self._registry = registry

    async def list_providers(self) -> list[ProviderResponse]:
        async with self._sessions() as session:
            providers = list(
                (
                    await session.scalars(
                        select(LLMProviderRecord).order_by(LLMProviderRecord.name)
                    )
                ).all()
            )
            models = list((await session.scalars(select(LLMModelRecord))).all())
        by_provider: dict[str, list[LLMModelRecord]] = {}
        for model in models:
            by_provider.setdefault(model.provider_id, []).append(model)
        return [
            self._provider_response(
                provider,
                by_provider.get(provider.id, []),
            )
            for provider in providers
        ]

    async def save_provider(
        self, provider_id: str | None, payload: ProviderWrite
    ) -> ProviderResponse:
        async with self._sessions() as session:
            record = await session.get(LLMProviderRecord, provider_id) if provider_id else None
            if provider_id and record is None:
                raise ResourceNotFoundError("LLM provider does not exist")
            now = datetime.now(UTC)
            if record is None:
                record = LLMProviderRecord(
                    id=str(uuid4()),
                    created_at=now,
                    updated_at=now,
                    slug=payload.slug,
                    name=payload.name,
                    provider_type=payload.provider_type,
                    base_url=payload.base_url,
                    headers=payload.headers,
                    enabled=payload.enabled,
                )
                session.add(record)
            record.slug = payload.slug
            record.name = payload.name
            record.provider_type = payload.provider_type
            record.base_url = payload.base_url
            record.headers = payload.headers
            record.enabled = payload.enabled
            record.updated_at = now
            if payload.clear_api_key:
                record.api_key_ciphertext = None
                record.api_key_hint = None
            if payload.api_key:
                record.api_key_ciphertext = self._cipher.encrypt(
                    payload.api_key.encode("utf-8")
                ).decode("ascii")
                record.api_key_hint = self._key_hint(payload.api_key)
            await session.commit()
            await session.refresh(record)
            models = list(
                (
                    await session.scalars(
                        select(LLMModelRecord).where(LLMModelRecord.provider_id == record.id)
                    )
                ).all()
            )
        await self.refresh_registry()
        return self._provider_response(record, models)

    async def delete_provider(self, provider_id: str) -> None:
        async with self._sessions() as session:
            result = await session.execute(
                delete(LLMProviderRecord).where(LLMProviderRecord.id == provider_id)
            )
            if result.rowcount == 0:
                raise ResourceNotFoundError("LLM provider does not exist")
            await session.commit()
        await self.refresh_registry()

    async def test_provider(self, provider_id: str) -> dict[str, Any]:
        async with self._sessions() as session:
            provider = await session.get(LLMProviderRecord, provider_id)
        if provider is None:
            raise ValueError("LLM provider does not exist")
        if provider.provider_type != "ollama_native":
            raise ValueError("Connection test currently supports Ollama providers")

        base_url = (provider.base_url or "http://localhost:11434").rstrip("/")
        headers = self._provider_headers(provider)
        try:
            async with httpx.AsyncClient(timeout=10) as client:
                response = await client.get(f"{base_url}/api/tags", headers=headers)
                response.raise_for_status()
                payload = response.json()
        except httpx.HTTPStatusError as exc:
            detail = exc.response.text[:300].strip()
            raise ValueError(
                f"Ollama returned HTTP {exc.response.status_code}: {detail or 'request failed'}"
            ) from exc
        except (httpx.HTTPError, ValueError) as exc:
            raise ValueError(f"Cannot connect to Ollama at {base_url}: {exc}") from exc
        models = payload.get("models", []) if isinstance(payload, dict) else []
        return {
            "status": "connected",
            "base_url": base_url,
            "model_count": len(models) if isinstance(models, list) else 0,
        }

    async def list_models(self) -> list[ModelResponse]:
        async with self._sessions() as session:
            providers = {
                item.id: item for item in (await session.scalars(select(LLMProviderRecord))).all()
            }
            models = list(
                (
                    await session.scalars(
                        select(LLMModelRecord).order_by(LLMModelRecord.display_name)
                    )
                ).all()
            )
        return [self._model_response(model, providers[model.provider_id]) for model in models]

    async def save_model(self, model_id: str | None, payload: ModelWrite) -> ModelResponse:
        async with self._sessions() as session:
            provider = await session.get(LLMProviderRecord, payload.provider_id)
            if provider is None:
                raise ValueError("LLM provider does not exist")
            record = await session.get(LLMModelRecord, model_id) if model_id else None
            if model_id and record is None:
                raise ResourceNotFoundError("LLM model does not exist")
            now = datetime.now(UTC)
            if record is None:
                record = LLMModelRecord(id=str(uuid4()), created_at=now, updated_at=now)
                session.add(record)
            for field_name, value in payload.model_dump().items():
                setattr(record, field_name, value)
            record.updated_at = now
            if payload.enabled and self._provider_ready(provider):
                self._build_model(record, provider)
            await session.commit()
            await session.refresh(record)
        await self.refresh_registry()
        return self._model_response(record, provider)

    async def delete_model(self, model_id: str) -> None:
        async with self._sessions() as session:
            result = await session.execute(
                delete(LLMModelRecord).where(LLMModelRecord.id == model_id)
            )
            if result.rowcount == 0:
                raise ResourceNotFoundError("LLM model does not exist")
            await session.commit()
        await self.refresh_registry()

    async def refresh_registry(self) -> None:
        async with self._sessions() as session:
            providers = {
                item.id: item for item in (await session.scalars(select(LLMProviderRecord))).all()
            }
            models = list(
                (
                    await session.scalars(
                        select(LLMModelRecord).where(LLMModelRecord.enabled.is_(True))
                    )
                ).all()
            )
        resolved: dict[str, Any] = {}
        for model in models:
            provider = providers[model.provider_id]
            if provider.enabled and self._provider_ready(provider):
                resolved[model.registry_name] = self._build_model(model, provider)
        self._registry.replace_all(resolved)

    def _build_model(self, model: LLMModelRecord, provider: LLMProviderRecord) -> Any:
        key = self._decrypt_key(provider)
        common: dict[str, Any] = {
            "model": model.model_id,
            "timeout": model.timeout_seconds,
            "max_retries": model.max_retries,
            **dict(model.extra or {}),
        }
        if model.temperature is not None:
            common["temperature"] = model.temperature
        if provider.provider_type == "anthropic":
            return ChatAnthropic(api_key=key, **common)
        if provider.provider_type == "google_genai":
            common.pop("timeout", None)
            return ChatGoogleGenerativeAI(google_api_key=key, **common)
        if provider.provider_type == "ollama_native":
            return ChatOllamaNativeReasoning(
                model=model.model_id,
                base_url=(provider.base_url or "http://localhost:11434").rstrip("/"),
                api_path="/api/chat",
                temperature=model.temperature if model.temperature is not None else 0.7,
                timeout=model.timeout_seconds,
                enable_thinking=model.enable_thinking,
                max_retries=model.max_retries,
                headers=self._provider_headers(provider) or None,
                request_options=dict(model.extra or {}),
            )
        return ChatOpenAI(
            api_key=key,
            base_url=provider.base_url,
            default_headers=dict(provider.headers or {}) or None,
            streaming=True,
            output_version="v1",
            **common,
        )

    def _decrypt_key(self, provider: LLMProviderRecord) -> str | None:
        if not provider.api_key_ciphertext:
            return None
        try:
            return self._cipher.decrypt(provider.api_key_ciphertext.encode("ascii")).decode("utf-8")
        except InvalidToken as exc:
            raise RuntimeError(f"Cannot decrypt API key for provider {provider.slug!r}") from exc

    def _provider_headers(self, provider: LLMProviderRecord) -> dict[str, str]:
        headers = dict(provider.headers or {})
        key = self._decrypt_key(provider)
        if key and not any(name.lower() == "authorization" for name in headers):
            headers["Authorization"] = f"Bearer {key}"
        return headers

    @staticmethod
    def _provider_ready(provider: LLMProviderRecord) -> bool:
        if provider.provider_type != "ollama_native":
            return bool(provider.api_key_ciphertext)
        hostname = urlparse(provider.base_url or "").hostname
        return hostname != "ollama.com" or bool(provider.api_key_ciphertext)

    @staticmethod
    def _key_hint(key: str) -> str:
        return "••••" + key[-4:] if len(key) >= 4 else "••••"

    def _provider_response(
        self, provider: LLMProviderRecord, models: list[LLMModelRecord]
    ) -> ProviderResponse:
        ready = provider.enabled and self._provider_ready(provider)
        return ProviderResponse(
            id=provider.id,
            slug=provider.slug,
            name=provider.name,
            provider_type=provider.provider_type,
            base_url=provider.base_url,
            has_api_key=bool(provider.api_key_ciphertext),
            api_key_hint=provider.api_key_hint,
            headers=dict(provider.headers or {}),
            enabled=provider.enabled,
            model_count=len(models),
            ready_model_count=sum(model.enabled and ready for model in models),
            created_at=provider.created_at,
            updated_at=provider.updated_at,
        )

    def _model_response(self, model: LLMModelRecord, provider: LLMProviderRecord) -> ModelResponse:
        return ModelResponse(
            id=model.id,
            provider_id=model.provider_id,
            provider_slug=provider.slug,
            provider_name=provider.name,
            provider_type=provider.provider_type,
            registry_name=model.registry_name,
            display_name=model.display_name,
            model_id=model.model_id,
            temperature=model.temperature,
            timeout_seconds=model.timeout_seconds,
            max_retries=model.max_retries,
            enable_thinking=model.enable_thinking,
            extra=dict(model.extra or {}),
            enabled=model.enabled,
            ready=model.enabled and provider.enabled and self._provider_ready(provider),
            created_at=model.created_at,
            updated_at=model.updated_at,
        )
