from __future__ import annotations

import json
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any

HOST = "0.0.0.0"
PORT = 8080


def _chunk(
    *,
    content: str = "",
    finish_reason: str | None = None,
    tool_calls: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    delta: dict[str, Any] = {}
    if content:
        delta["content"] = content
    if tool_calls:
        delta["tool_calls"] = tool_calls
    return {
        "id": "chatcmpl-integration",
        "object": "chat.completion.chunk",
        "created": int(time.time()),
        "model": "integration-model",
        "choices": [
            {
                "index": 0,
                "delta": delta,
                "finish_reason": finish_reason,
            }
        ],
    }


class Handler(BaseHTTPRequestHandler):
    server_version = "AgentPlatformFakeOpenAI/1.0"

    def log_message(self, fmt: str, *args: object) -> None:
        print(fmt % args, flush=True)

    def _json(self, status: int, payload: dict[str, Any]) -> None:
        body = json.dumps(payload).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self) -> None:  # noqa: N802
        if self.path == "/health":
            self._json(200, {"status": "ok"})
            return
        self._json(404, {"error": "not_found"})

    def do_POST(self) -> None:  # noqa: N802
        if self.path != "/v1/chat/completions":
            self._json(404, {"error": "not_found"})
            return
        length = int(self.headers.get("content-length", "0"))
        request = json.loads(self.rfile.read(length) or b"{}")
        messages = request.get("messages") or []
        e2e_interrupt = any(
            "E2E_A2UI_INTERRUPT" in str(message.get("content", ""))
            for message in messages
            if isinstance(message, dict)
        )
        resumed = any(
            isinstance(message, dict) and message.get("role") == "tool" for message in messages
        )
        clarification = json.dumps(
            [
                {
                    "version": "v0.9.1",
                    "createSurface": {"surfaceId": "e2e-clarification", "catalogId": "basic-v1"},
                },
                {
                    "version": "v0.9.1",
                    "updateComponents": {
                        "surfaceId": "e2e-clarification",
                        "components": [
                            {
                                "id": "root",
                                "component": "Card",
                                "title": "Clarification",
                                "children": ["choice", "submit"],
                            },
                            {
                                "id": "choice",
                                "component": "Input",
                                "label": "Choice",
                                "path": "/choice",
                                "required": True,
                            },
                            {
                                "id": "submit",
                                "component": "Button",
                                "text": "Submit",
                                "action": {"name": "submit_clarification"},
                            },
                        ],
                    },
                },
            ],
            separators=(",", ":"),
        )
        should_interrupt = e2e_interrupt and not resumed and bool(request.get("tools"))
        if not request.get("stream"):
            if should_interrupt:
                self._json(
                    200,
                    {
                        "id": "chatcmpl-integration",
                        "object": "chat.completion",
                        "created": int(time.time()),
                        "model": request.get("model", "integration-model"),
                        "choices": [
                            {
                                "index": 0,
                                "message": {
                                    "role": "assistant",
                                    "content": None,
                                    "tool_calls": [
                                        {
                                            "id": "call_e2e_input",
                                            "type": "function",
                                            "function": {
                                                "name": "request_user_input",
                                                "arguments": json.dumps(
                                                    {"messages_json": clarification}
                                                ),
                                            },
                                        }
                                    ],
                                },
                                "finish_reason": "tool_calls",
                            }
                        ],
                        "usage": {"prompt_tokens": 11, "completion_tokens": 7, "total_tokens": 18},
                    },
                )
                return
            self._json(
                200,
                {
                    "id": "chatcmpl-integration",
                    "object": "chat.completion",
                    "created": int(time.time()),
                    "model": request.get("model", "integration-model"),
                    "choices": [
                        {
                            "index": 0,
                            "message": {
                                "role": "assistant",
                                "content": "Integration response completed.",
                            },
                            "finish_reason": "stop",
                        }
                    ],
                    "usage": {"prompt_tokens": 5, "completion_tokens": 4, "total_tokens": 9},
                },
            )
            return

        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream")
        self.send_header("Cache-Control", "no-cache")
        self.send_header("Connection", "close")
        self.end_headers()
        if should_interrupt:
            tool_call = {
                "index": 0,
                "id": "call_e2e_input",
                "type": "function",
                "function": {
                    "name": "request_user_input",
                    "arguments": json.dumps({"messages_json": clarification}),
                },
            }
            for payload in (_chunk(tool_calls=[tool_call]), _chunk(finish_reason="tool_calls")):
                self.wfile.write(f"data: {json.dumps(payload)}\n\n".encode())
                self.wfile.flush()
            self.wfile.write(b"data: [DONE]\n\n")
            self.wfile.flush()
            return
        for payload in (
            _chunk(content="Integration "),
            _chunk(content="response completed."),
            _chunk(finish_reason="stop"),
        ):
            self.wfile.write(f"data: {json.dumps(payload)}\n\n".encode())
            self.wfile.flush()
        self.wfile.write(b"data: [DONE]\n\n")
        self.wfile.flush()


if __name__ == "__main__":
    print(f"Fake OpenAI server listening on {HOST}:{PORT}", flush=True)
    ThreadingHTTPServer((HOST, PORT), Handler).serve_forever()
