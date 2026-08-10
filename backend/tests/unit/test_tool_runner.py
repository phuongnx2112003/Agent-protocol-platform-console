from __future__ import annotations

import pytest
from fastapi import HTTPException

from agent_platform.tool_runner import ExecuteRequest, execute


@pytest.mark.asyncio
async def test_python_tool_runner_rejects_diagnostic_output_over_limit() -> None:
    payload = ExecuteRequest(
        code="def run(arguments):\n    print('x' * 100_001)\n    return 'unreachable'\n",
        timeout_seconds=5,
    )

    with pytest.raises(HTTPException, match="diagnostic output exceeded"):
        await execute(payload)
