from __future__ import annotations

import asyncio
import json
import os
import resource
import sys
from typing import Any

from fastapi import FastAPI, HTTPException
from pydantic import BaseModel, Field

app = FastAPI(title="Isolated Python Tool Runner", docs_url=None, redoc_url=None)


class ExecuteRequest(BaseModel):
    code: str = Field(min_length=1, max_length=100_000)
    arguments: dict[str, Any] = Field(default_factory=dict)
    timeout_seconds: float = Field(default=10, gt=0, le=120)


WRAPPER = r"""import asyncio, contextlib, inspect, io, json, sys
payload = json.loads(sys.stdin.read())
namespace = {"__name__": "__tool__"}
class LimitedWriter(io.StringIO):
    def __init__(self, limit):
        super().__init__()
        self.limit = limit
        self.size = 0
    def write(self, value):
        self.size += len(value.encode("utf-8"))
        if self.size > self.limit:
            raise ValueError("Tool diagnostic output exceeded 100 KB")
        return super().write(value)
diagnostics = LimitedWriter(100_000)
try:
    with contextlib.redirect_stdout(diagnostics):
        exec(compile(payload["code"], "<managed-tool>", "exec"), namespace)
        function = namespace.get("run")
        if not callable(function):
            raise ValueError("Code must define run(arguments)")
        result = function(payload["arguments"])
        if inspect.isawaitable(result):
            result = asyncio.run(result)
    json.dumps(result)
    print(json.dumps({"result": result}, ensure_ascii=False))
except Exception as exc:
    print(json.dumps({"error": f"{type(exc).__name__}: {exc}"}, ensure_ascii=False))
    sys.exit(1)
"""


def _isolate_child() -> None:
    resource.setrlimit(resource.RLIMIT_CPU, (10, 10))
    resource.setrlimit(resource.RLIMIT_AS, (384 * 1024 * 1024, 384 * 1024 * 1024))
    resource.setrlimit(resource.RLIMIT_NOFILE, (64, 64))
    resource.setrlimit(resource.RLIMIT_NPROC, (16, 16))
    if os.getuid() == 0:
        os.setgroups([])
        os.setgid(65534)
        os.setuid(65534)


@app.post("/execute")
async def execute(payload: ExecuteRequest) -> dict[str, Any]:
    process = await asyncio.create_subprocess_exec(
        sys.executable,
        "-I",
        "-c",
        WRAPPER,
        stdin=asyncio.subprocess.PIPE,
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.PIPE,
        cwd="/tmp",
        env={"HOME": "/tmp", "PATH": "/usr/local/bin:/usr/bin:/bin", "PYTHONIOENCODING": "utf-8"},
        preexec_fn=_isolate_child,
    )
    request_bytes = json.dumps(
        {"code": payload.code, "arguments": payload.arguments}, ensure_ascii=False
    ).encode()
    try:
        stdout, stderr = await asyncio.wait_for(
            process.communicate(request_bytes), timeout=payload.timeout_seconds
        )
    except TimeoutError as exc:
        process.kill()
        await process.wait()
        raise HTTPException(status_code=422, detail="Execution timed out") from exc
    if len(stdout) > 1_000_000 or len(stderr) > 100_000:
        raise HTTPException(status_code=422, detail="Execution output exceeded its limit")
    try:
        result = json.loads(stdout.decode())
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise HTTPException(status_code=422, detail="Runner produced invalid output") from exc
    if process.returncode or "error" in result:
        detail = result.get("error") or stderr.decode(errors="replace")[-1000:]
        raise HTTPException(status_code=422, detail=detail)
    return result
