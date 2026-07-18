from __future__ import annotations

import asyncio
import base64
import hashlib
import ipaddress
import json
import socket
from datetime import UTC, datetime
from typing import Any, Literal
from urllib.parse import urlparse
from uuid import uuid4

import httpx
from cryptography.fernet import Fernet, InvalidToken
from langchain_core.tools import StructuredTool
from pydantic import BaseModel, Field, field_validator, model_validator
from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from agent_platform.application.agents.tools import ToolRegistry
from agent_platform.core.errors import ResourceNotFoundError
from agent_platform.security.models import ManagedToolRecord

HttpMethod = Literal["GET", "POST", "PUT", "PATCH", "DELETE"]
ResponseMode = Literal["json", "text"]
ToolType = Literal["http_json", "python"]

DEFAULT_INPUT_SCHEMA: dict[str, Any] = {
    "type": "object",
    "properties": {},
    "additionalProperties": True,
}


class ManagedToolWrite(BaseModel):
    name: str = Field(min_length=2, max_length=100, pattern=r"^[a-zA-Z][a-zA-Z0-9_-]*$")
    display_name: str = Field(min_length=1, max_length=200)
    description: str = Field(min_length=8, max_length=4000)
    tool_type: ToolType = "http_json"
    code: str | None = Field(default=None, max_length=100_000)
    url: str | None = Field(default=None, max_length=1000)
    method: HttpMethod = "POST"
    headers: dict[str, str] = Field(default_factory=dict)
    auth_header: str = Field(default="Authorization", min_length=1, max_length=200)
    auth_prefix: str = Field(default="Bearer", max_length=100)
    api_key: str | None = Field(default=None, max_length=20_000)
    clear_api_key: bool = False
    input_schema: dict[str, Any] = Field(default_factory=lambda: dict(DEFAULT_INPUT_SCHEMA))
    response_mode: ResponseMode = "json"
    timeout_seconds: float = Field(default=30, gt=0, le=120)
    allow_private_network: bool = False
    enabled: bool = True

    @field_validator("url")
    @classmethod
    def valid_url(cls, value: str | None) -> str | None:
        if value is None:
            return value
        parsed = urlparse(value)
        if parsed.scheme not in {"http", "https"} or not parsed.hostname:
            raise ValueError("Tool URL must be an absolute HTTP or HTTPS URL")
        if parsed.username or parsed.password:
            raise ValueError("Credentials are not allowed inside the tool URL")
        return value

    @model_validator(mode="after")
    def valid_type_configuration(self) -> ManagedToolWrite:
        if self.tool_type == "http_json" and not self.url:
            raise ValueError("HTTP tool requires an endpoint URL")
        if self.tool_type == "python":
            code = self.code or ""
            if "def run(" not in code and "async def run(" not in code:
                raise ValueError("Python tool code must define run(arguments)")
        return self

    @field_validator("input_schema")
    @classmethod
    def valid_schema(cls, value: dict[str, Any]) -> dict[str, Any]:
        if value.get("type") != "object" or not isinstance(value.get("properties", {}), dict):
            raise ValueError("Input schema must be a JSON Schema object with properties")
        return value

    @field_validator("headers")
    @classmethod
    def valid_headers(cls, value: dict[str, str]) -> dict[str, str]:
        forbidden = {"host", "content-length", "transfer-encoding"}
        for name, header_value in value.items():
            if not name.strip() or name.lower() in forbidden:
                raise ValueError(f"Header {name!r} is empty or managed by the HTTP client")
            if "\r" in name or "\n" in name or "\r" in header_value or "\n" in header_value:
                raise ValueError("HTTP headers must not contain line breaks")
        return value

    @field_validator("auth_header")
    @classmethod
    def valid_auth_header(cls, value: str) -> str:
        if "\r" in value or "\n" in value or value.lower() in {"host", "content-length"}:
            raise ValueError("Invalid API key header")
        return value


class ManagedToolResponse(BaseModel):
    id: str
    name: str
    display_name: str
    description: str
    tool_type: ToolType
    code: str | None
    url: str | None
    method: HttpMethod
    headers: dict[str, str]
    auth_header: str
    auth_prefix: str
    has_api_key: bool
    api_key_hint: str | None
    input_schema: dict[str, Any]
    response_mode: ResponseMode
    timeout_seconds: float
    allow_private_network: bool
    enabled: bool
    created_at: datetime
    updated_at: datetime


class ToolTestRequest(BaseModel):
    input: dict[str, Any] = Field(default_factory=dict)


class ManagedToolCatalogService:
    def __init__(
        self,
        *,
        sessions: async_sessionmaker[AsyncSession],
        registry: ToolRegistry,
        encryption_secret: str,
        runner_socket: str,
    ) -> None:
        key = base64.urlsafe_b64encode(hashlib.sha256(encryption_secret.encode()).digest())
        self._cipher = Fernet(key)
        self._sessions = sessions
        self._registry = registry
        self._runner_socket = runner_socket

    async def list_tools(self) -> list[ManagedToolResponse]:
        async with self._sessions() as session:
            records = list(
                (
                    await session.scalars(
                        select(ManagedToolRecord).order_by(ManagedToolRecord.display_name)
                    )
                ).all()
            )
        return [self._response(record) for record in records]

    async def save_tool(
        self, tool_id: str | None, payload: ManagedToolWrite
    ) -> ManagedToolResponse:
        if payload.name in self._registry.native_names():
            raise ValueError(f"Tool name {payload.name!r} is reserved by a native tool")
        async with self._sessions() as session:
            record = await session.get(ManagedToolRecord, tool_id) if tool_id else None
            if tool_id and record is None:
                raise ResourceNotFoundError("Managed tool does not exist")
            same_name = await session.scalar(
                select(ManagedToolRecord).where(ManagedToolRecord.name == payload.name)
            )
            if same_name is not None and same_name.id != tool_id:
                raise ValueError(f"Tool name {payload.name!r} already exists")
            now = datetime.now(UTC)
            if record is None:
                record = ManagedToolRecord(id=str(uuid4()), created_at=now, updated_at=now)
                session.add(record)
            for field in (
                "name",
                "display_name",
                "description",
                "tool_type",
                "code",
                "url",
                "method",
                "headers",
                "auth_header",
                "auth_prefix",
                "input_schema",
                "response_mode",
                "timeout_seconds",
                "allow_private_network",
                "enabled",
            ):
                setattr(record, field, getattr(payload, field))
            if payload.clear_api_key:
                record.api_key_ciphertext = None
                record.api_key_hint = None
            if payload.api_key:
                record.api_key_ciphertext = self._cipher.encrypt(payload.api_key.encode()).decode()
                record.api_key_hint = self._key_hint(payload.api_key)
            record.updated_at = now
            if payload.enabled:
                self._build_tool(record)
            await session.commit()
            await session.refresh(record)
        await self.refresh_registry()
        return self._response(record)

    async def delete_tool(self, tool_id: str) -> None:
        async with self._sessions() as session:
            result = await session.execute(
                delete(ManagedToolRecord).where(ManagedToolRecord.id == tool_id)
            )
            if result.rowcount == 0:
                raise ResourceNotFoundError("Managed tool does not exist")
            await session.commit()
        await self.refresh_registry()

    async def test_tool(self, tool_id: str, arguments: dict[str, Any]) -> dict[str, Any]:
        async with self._sessions() as session:
            record = await session.get(ManagedToolRecord, tool_id)
        if record is None:
            raise ResourceNotFoundError("Managed tool does not exist")
        started = asyncio.get_running_loop().time()
        result = await self._invoke(record, arguments)
        duration = round((asyncio.get_running_loop().time() - started) * 1000)
        return {"status": "connected", "duration_ms": duration, "result": result}

    async def refresh_registry(self) -> None:
        async with self._sessions() as session:
            records = list(
                (
                    await session.scalars(
                        select(ManagedToolRecord).where(ManagedToolRecord.enabled.is_(True))
                    )
                ).all()
            )
        tools = {record.name: self._build_tool(record) for record in records}
        self._registry.replace_managed(tools)

    def _build_tool(self, record: ManagedToolRecord) -> StructuredTool:
        async def invoke(**kwargs: Any) -> str:
            return await self._invoke(record, kwargs)

        return StructuredTool.from_function(
            coroutine=invoke,
            name=record.name,
            description=record.description,
            args_schema=dict(record.input_schema or DEFAULT_INPUT_SCHEMA),
        )

    async def _invoke(self, record: ManagedToolRecord, arguments: dict[str, Any]) -> str:
        if record.tool_type == "python":
            return await self._invoke_python(record, arguments)
        if not record.url:
            raise ValueError("HTTP tool has no endpoint URL")
        await self._validate_destination(record.url, record.allow_private_network)
        headers = dict(record.headers or {})
        key = self._decrypt_key(record)
        if key:
            headers[record.auth_header] = f"{record.auth_prefix} {key}".strip()
        request: dict[str, Any] = {"headers": headers}
        if record.method in {"GET", "DELETE"}:
            request["params"] = arguments
        else:
            request["json"] = arguments
        try:
            async with httpx.AsyncClient(
                timeout=record.timeout_seconds, follow_redirects=False
            ) as client:
                response = await client.request(record.method, record.url, **request)
                response.raise_for_status()
        except httpx.HTTPStatusError as exc:
            detail = exc.response.text[:500].strip()
            raise ValueError(
                f"Tool endpoint returned HTTP {exc.response.status_code}: {detail}"
            ) from exc
        except httpx.HTTPError as exc:
            raise ValueError(f"Cannot call tool endpoint: {exc}") from exc
        if len(response.content) > 1_000_000:
            raise ValueError("Tool response exceeds the 1 MB safety limit")
        if record.response_mode == "text":
            return response.text
        try:
            return json.dumps(response.json(), ensure_ascii=False)
        except ValueError as exc:
            raise ValueError("Tool expected JSON but endpoint returned another format") from exc

    async def _invoke_python(self, record: ManagedToolRecord, arguments: dict[str, Any]) -> str:
        transport = httpx.AsyncHTTPTransport(uds=self._runner_socket)
        try:
            async with httpx.AsyncClient(
                transport=transport,
                base_url="http://tool-runner",
                timeout=record.timeout_seconds + 2,
            ) as client:
                response = await client.post(
                    "/execute",
                    json={
                        "code": record.code or "",
                        "arguments": arguments,
                        "timeout_seconds": record.timeout_seconds,
                    },
                )
                response.raise_for_status()
                payload = response.json()
        except httpx.HTTPStatusError as exc:
            detail = exc.response.json().get("detail", exc.response.text[:500])
            raise ValueError(f"Python tool failed: {detail}") from exc
        except httpx.HTTPError as exc:
            raise ValueError("Python tool runner is unavailable") from exc
        result = payload.get("result")
        if isinstance(result, str):
            return result
        return json.dumps(result, ensure_ascii=False)

    async def _validate_destination(self, url: str, allow_private: bool) -> None:
        if allow_private:
            return
        hostname = urlparse(url).hostname
        if not hostname:
            raise ValueError("Tool URL has no hostname")
        try:
            addresses = await asyncio.to_thread(socket.getaddrinfo, hostname, None)
        except socket.gaierror as exc:
            raise ValueError(f"Cannot resolve tool hostname {hostname!r}") from exc
        for item in addresses:
            address = ipaddress.ip_address(item[4][0])
            if not address.is_global:
                raise ValueError(
                    "Private, loopback, link-local and reserved destinations are "
                    "blocked; enable private network access only for trusted "
                    "internal services"
                )

    def _decrypt_key(self, record: ManagedToolRecord) -> str | None:
        if not record.api_key_ciphertext:
            return None
        try:
            return self._cipher.decrypt(record.api_key_ciphertext.encode()).decode()
        except InvalidToken as exc:
            raise RuntimeError(f"Cannot decrypt API key for tool {record.name!r}") from exc

    def _response(self, record: ManagedToolRecord) -> ManagedToolResponse:
        return ManagedToolResponse(
            id=record.id,
            name=record.name,
            display_name=record.display_name,
            description=record.description,
            tool_type=record.tool_type,
            code=record.code,
            url=record.url,
            method=record.method,
            headers=dict(record.headers or {}),
            auth_header=record.auth_header,
            auth_prefix=record.auth_prefix,
            has_api_key=bool(record.api_key_ciphertext),
            api_key_hint=record.api_key_hint,
            input_schema=dict(record.input_schema or {}),
            response_mode=record.response_mode,
            timeout_seconds=record.timeout_seconds,
            allow_private_network=record.allow_private_network,
            enabled=record.enabled,
            created_at=record.created_at,
            updated_at=record.updated_at,
        )

    @staticmethod
    def _key_hint(key: str) -> str:
        return "••••" + key[-4:] if len(key) >= 4 else "••••"
