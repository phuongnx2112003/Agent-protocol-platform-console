from __future__ import annotations

import json
from collections.abc import AsyncIterator, Callable, Iterator, Sequence
from typing import Any

import httpx
import requests
from langchain_core.callbacks import AsyncCallbackManagerForLLMRun, CallbackManagerForLLMRun
from langchain_core.language_models.chat_models import BaseChatModel
from langchain_core.messages import (
    AIMessage,
    AIMessageChunk,
    BaseMessage,
    HumanMessage,
    SystemMessage,
    ToolMessage,
)
from langchain_core.messages.tool import tool_call_chunk
from langchain_core.outputs import ChatGeneration, ChatGenerationChunk, ChatResult
from langchain_core.tools import BaseTool
from langchain_core.utils.function_calling import convert_to_openai_tool
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry


class ChatOllamaNativeReasoning(BaseChatModel):
    """LangChain chat-model adapter for Ollama-native ``/api/chat`` endpoints.

    This adapter intentionally targets the Ollama-native request and response
    schema. It is not a universal provider adapter. Cloud providers should use
    their native LangChain integrations or a registered ``BaseChatModel``.
    """

    model: str
    base_url: str = "http://localhost:11434"
    api_path: str = "/api/chat"
    temperature: float = 0.7
    timeout: float = 120.0
    enable_thinking: bool = True
    max_retries: int = 2
    headers: dict[str, str] | None = None
    request_options: dict[str, Any] | None = None

    bound_tools: list[dict[str, Any]] | None = None
    tool_choice: str | dict[str, Any] | bool | None = None

    @property
    def _llm_type(self) -> str:
        return "ollama-native-reasoning"

    @property
    def _identifying_params(self) -> dict[str, Any]:
        return {
            "model": self.model,
            "base_url": self.base_url,
            "api_path": self.api_path,
            "enable_thinking": self.enable_thinking,
        }

    @property
    def chat_url(self) -> str:
        return f"{self.base_url.rstrip('/')}/{self.api_path.lstrip('/')}"

    def bind_tools(
        self,
        tools: Sequence[dict[str, Any] | type | Callable[..., Any] | BaseTool],
        *,
        tool_choice: str | dict[str, Any] | bool | None = None,
        **kwargs: Any,
    ) -> ChatOllamaNativeReasoning:
        del kwargs
        return self.model_copy(
            update={
                "bound_tools": [convert_to_openai_tool(tool) for tool in tools],
                "tool_choice": tool_choice,
            }
        )

    def _convert_messages(self, messages: list[BaseMessage]) -> list[dict[str, Any]]:
        converted: list[dict[str, Any]] = []
        for message in messages:
            if isinstance(message, HumanMessage):
                converted.append(
                    {"role": "user", "content": self._serialize_text_content(message.content)}
                )
                continue
            if isinstance(message, SystemMessage):
                converted.append(
                    {"role": "system", "content": self._serialize_text_content(message.content)}
                )
                continue
            if isinstance(message, AIMessage):
                item: dict[str, Any] = {
                    "role": "assistant",
                    "content": self._serialize_text_content(message.content),
                }
                if message.tool_calls:
                    item["tool_calls"] = [
                        {
                            "id": call.get("id") or f"call_{index}",
                            "type": "function",
                            "function": {
                                "index": index,
                                "name": call["name"],
                                # Ollama-native expects an object here. A JSON
                                # string is the OpenAI-compatible shape and
                                # breaks the next turn after a tool result.
                                "arguments": call.get("args", {}),
                            },
                        }
                        for index, call in enumerate(message.tool_calls)
                        if call.get("name")
                    ]
                converted.append(item)
                continue
            if isinstance(message, ToolMessage):
                item = {
                    "role": "tool",
                    "content": self._serialize_tool_content(message.content),
                }
                if message.tool_call_id:
                    item["tool_call_id"] = message.tool_call_id
                if message.name:
                    item["tool_name"] = message.name
                converted.append(item)
                continue
            converted.append(
                {"role": "user", "content": self._serialize_text_content(message.content)}
            )
        return converted

    @staticmethod
    def _serialize_text_content(content: Any) -> str:
        if content is None:
            return ""
        if isinstance(content, str):
            return content
        if isinstance(content, list):
            text_parts: list[str] = []
            for item in content:
                if isinstance(item, str):
                    text_parts.append(item)
                    continue
                if not isinstance(item, dict):
                    continue
                item_type = str(item.get("type") or "")
                # Do not send prior hidden reasoning back to the provider.
                if item_type in {"reasoning", "thinking", "analysis"}:
                    continue
                text = item.get("text")
                if isinstance(text, str):
                    text_parts.append(text)
                    continue
                if item_type == "tool_result" and isinstance(item.get("content"), str):
                    text_parts.append(item["content"])
            return "\n".join(part for part in text_parts if part)
        if isinstance(content, dict) and isinstance(content.get("text"), str):
            return content["text"]
        return str(content)

    def _serialize_tool_content(self, content: Any) -> str:
        serialized = self._serialize_text_content(content)
        try:
            parsed = json.loads(serialized)
        except (TypeError, json.JSONDecodeError):
            return serialized
        return json.dumps(parsed, ensure_ascii=False)

    def _build_payload(
        self,
        messages: list[BaseMessage],
        *,
        stop: list[str] | None,
        stream: bool,
        kwargs: dict[str, Any],
    ) -> dict[str, Any]:
        payload: dict[str, Any] = {
            "model": self.model,
            "messages": self._convert_messages(messages),
            "stream": stream,
            "think": self.enable_thinking,
            "options": {"temperature": self.temperature},
        }
        if self.request_options:
            payload.update(self.request_options)
        if stop:
            payload["stop"] = stop
        if self.bound_tools:
            payload["tools"] = self.bound_tools
        if self.tool_choice is not None:
            payload["tool_choice"] = self.tool_choice

        # Runtime kwargs are allowed only for provider payload fields. Core
        # routing fields are restored afterwards to prevent accidental override.
        payload.update(kwargs)
        payload["model"] = self.model
        payload["messages"] = self._convert_messages(messages)
        payload["stream"] = stream
        return payload

    @staticmethod
    def _extract_message_fields(data: dict[str, Any]) -> tuple[str, str | None]:
        message = data.get("message")
        if not isinstance(message, dict):
            message = {}
        content = message.get("content") or data.get("content") or data.get("response") or ""
        reasoning = (
            message.get("thinking")
            or message.get("reasoning")
            or message.get("reasoning_content")
            or data.get("thinking")
            or data.get("reasoning")
            or data.get("reasoning_content")
        )
        return str(content), str(reasoning) if reasoning else None

    @staticmethod
    def _raw_tool_calls(data: dict[str, Any]) -> list[dict[str, Any]]:
        message = data.get("message")
        if not isinstance(message, dict):
            message = {}
        raw = message.get("tool_calls") or data.get("tool_calls") or []
        return [item for item in raw if isinstance(item, dict)]

    @classmethod
    def _extract_tool_calls(cls, data: dict[str, Any]) -> list[dict[str, Any]]:
        result: list[dict[str, Any]] = []
        for index, raw_call in enumerate(cls._raw_tool_calls(data)):
            function = raw_call.get("function")
            if not isinstance(function, dict):
                function = {}
            name = raw_call.get("name") or function.get("name")
            raw_args = raw_call.get("args")
            if raw_args is None:
                raw_args = function.get("arguments", {})
            if isinstance(raw_args, str):
                try:
                    args = json.loads(raw_args)
                except json.JSONDecodeError:
                    args = {"__raw_args": raw_args}
            elif isinstance(raw_args, dict):
                args = raw_args
            else:
                args = {"value": raw_args}
            if name:
                result.append(
                    {
                        "id": raw_call.get("id") or f"call_{index}",
                        "name": str(name),
                        "args": args,
                    }
                )
        return result

    @classmethod
    def _extract_tool_call_chunks(cls, data: dict[str, Any]) -> list[dict[str, Any]]:
        result: list[dict[str, Any]] = []
        for index, raw_call in enumerate(cls._raw_tool_calls(data)):
            function = raw_call.get("function")
            if not isinstance(function, dict):
                function = {}
            name = raw_call.get("name") or function.get("name")
            raw_args = raw_call.get("args")
            if raw_args is None:
                raw_args = function.get("arguments")
            if isinstance(raw_args, str):
                args = raw_args
            else:
                args = json.dumps(raw_args or {}, ensure_ascii=False, separators=(",", ":"))
            result.append(
                tool_call_chunk(
                    name=str(name) if name else None,
                    args=args,
                    id=str(raw_call.get("id") or f"call_{index}"),
                    index=index,
                )
            )
        return result

    def _build_ai_message(self, data: dict[str, Any]) -> AIMessage:
        content, reasoning = self._extract_message_fields(data)
        additional_kwargs: dict[str, Any] = {}
        if reasoning:
            additional_kwargs["reasoning_content"] = reasoning
        return AIMessage(
            content=content,
            tool_calls=self._extract_tool_calls(data),
            additional_kwargs=additional_kwargs,
            response_metadata=data,
        )

    @staticmethod
    def _raise_for_status(
        response: requests.Response | httpx.Response,
        payload: dict[str, Any],
    ) -> None:
        try:
            response.raise_for_status()
        except (requests.HTTPError, httpx.HTTPStatusError) as exc:
            try:
                body = response.text[:2000]
            except httpx.ResponseNotRead:
                body = "<streaming response body was not read>"
            preview = {
                "model": payload.get("model"),
                "stream": payload.get("stream"),
                "think": payload.get("think"),
                "message_roles": [
                    item.get("role")
                    for item in payload.get("messages", [])
                    if isinstance(item, dict)
                ],
                "tools_count": len(payload.get("tools") or []),
            }
            reason = (
                response.reason_phrase
                if isinstance(response, httpx.Response)
                else response.reason
            )
            raise RuntimeError(
                "Ollama-native chat request failed "
                f"({response.status_code} {reason}). Response body: {body}. "
                f"Request preview: {json.dumps(preview, ensure_ascii=False)}"
            ) from exc

    @staticmethod
    def _parse_stream_line(line: str) -> dict[str, Any] | None:
        stripped = line.strip()
        if not stripped or stripped.startswith(":"):
            return None
        if stripped.startswith(("event:", "id:", "retry:")):
            return None
        if stripped.startswith("data:"):
            stripped = stripped.removeprefix("data:").strip()
        if stripped == "[DONE]":
            return {"done": True, "_sentinel": True}
        try:
            value = json.loads(stripped)
        except json.JSONDecodeError as exc:
            raise RuntimeError(f"Invalid JSON stream frame: {stripped[:500]}") from exc
        if not isinstance(value, dict):
            raise RuntimeError("Chat stream frame must be a JSON object")
        return value


    def _sync_session(self) -> requests.Session:
        session = requests.Session()
        retry = Retry(
            total=self.max_retries,
            connect=self.max_retries,
            read=0,
            status=0,
            other=0,
            allowed_methods=frozenset({"POST"}),
            raise_on_status=False,
        )
        adapter = HTTPAdapter(max_retries=retry)
        session.mount("http://", adapter)
        session.mount("https://", adapter)
        return session

    def _generate(
        self,
        messages: list[BaseMessage],
        stop: list[str] | None = None,
        run_manager: CallbackManagerForLLMRun | None = None,
        **kwargs: Any,
    ) -> ChatResult:
        del run_manager
        payload = self._build_payload(messages, stop=stop, stream=False, kwargs=kwargs)
        with self._sync_session() as session:
            response = session.post(
                self.chat_url,
                json=payload,
                headers=self.headers,
                timeout=self.timeout,
            )
        self._raise_for_status(response, payload)
        return ChatResult(
            generations=[ChatGeneration(message=self._build_ai_message(response.json()))]
        )

    async def _agenerate(
        self,
        messages: list[BaseMessage],
        stop: list[str] | None = None,
        run_manager: AsyncCallbackManagerForLLMRun | None = None,
        **kwargs: Any,
    ) -> ChatResult:
        del run_manager
        payload = self._build_payload(messages, stop=stop, stream=False, kwargs=kwargs)
        transport = httpx.AsyncHTTPTransport(retries=self.max_retries)
        async with httpx.AsyncClient(timeout=self.timeout, transport=transport) as client:
            response = await client.post(self.chat_url, json=payload, headers=self.headers)
        self._raise_for_status(response, payload)
        return ChatResult(
            generations=[ChatGeneration(message=self._build_ai_message(response.json()))]
        )

    def _stream(
        self,
        messages: list[BaseMessage],
        stop: list[str] | None = None,
        run_manager: CallbackManagerForLLMRun | None = None,
        **kwargs: Any,
    ) -> Iterator[ChatGenerationChunk]:
        payload = self._build_payload(messages, stop=stop, stream=True, kwargs=kwargs)
        with self._sync_session() as session, session.post(
            self.chat_url,
            json=payload,
            headers=self.headers,
            timeout=self.timeout,
            stream=True,
        ) as response:
            self._raise_for_status(response, payload)
            for raw_line in response.iter_lines(decode_unicode=True):
                if raw_line is None:
                    continue
                data = self._parse_stream_line(raw_line)
                if data is None:
                    continue
                if data.get("_sentinel"):
                    break
                yield from self._chunks_from_data(data, run_manager=run_manager)
                if data.get("done"):
                    break

    async def _astream(
        self,
        messages: list[BaseMessage],
        stop: list[str] | None = None,
        run_manager: AsyncCallbackManagerForLLMRun | None = None,
        **kwargs: Any,
    ) -> AsyncIterator[ChatGenerationChunk]:
        payload = self._build_payload(messages, stop=stop, stream=True, kwargs=kwargs)
        transport = httpx.AsyncHTTPTransport(retries=self.max_retries)
        async with httpx.AsyncClient(timeout=self.timeout, transport=transport) as client:
            async with client.stream(
                "POST",
                self.chat_url,
                json=payload,
                headers=self.headers,
            ) as response:
                if response.is_error:
                    await response.aread()
                self._raise_for_status(response, payload)
                async for raw_line in response.aiter_lines():
                    data = self._parse_stream_line(raw_line)
                    if data is None:
                        continue
                    if data.get("_sentinel"):
                        break
                    for chunk in self._chunks_from_data(data, run_manager=None):
                        message = chunk.message
                        if (
                            run_manager
                            and message.response_metadata.get("_custom_channel") == "answer"
                            and message.content
                        ):
                            await run_manager.on_llm_new_token(str(message.content), chunk=chunk)
                        yield chunk
                    if data.get("done"):
                        break

    def _chunks_from_data(
        self,
        data: dict[str, Any],
        *,
        run_manager: CallbackManagerForLLMRun | None,
    ) -> Iterator[ChatGenerationChunk]:
        emitted = False
        tool_chunks = self._extract_tool_call_chunks(data)
        if tool_chunks:
            emitted = True
            yield ChatGenerationChunk(
                message=AIMessageChunk(
                    content="",
                    tool_call_chunks=tool_chunks,
                    response_metadata={**data, "_custom_channel": "tool_call"},
                )
            )

        content, reasoning = self._extract_message_fields(data)
        if reasoning:
            emitted = True
            yield ChatGenerationChunk(
                message=AIMessageChunk(
                    content="",
                    additional_kwargs={"reasoning_content": reasoning},
                    response_metadata={**data, "_custom_channel": "reasoning"},
                )
            )
        if content:
            emitted = True
            chunk = ChatGenerationChunk(
                message=AIMessageChunk(
                    content=content,
                    response_metadata={**data, "_custom_channel": "answer"},
                )
            )
            if run_manager:
                run_manager.on_llm_new_token(content, chunk=chunk)
            yield chunk
        if data.get("done") and not emitted:
            # Ollama may finish the turn with no textual content after a tool
            # result. LangChain still requires one generation chunk.
            yield ChatGenerationChunk(
                message=AIMessageChunk(content="", response_metadata=data)
            )
