from __future__ import annotations

import asyncio
import os

# Set process role before importing Settings/create_application, which cache settings.
os.environ.setdefault("RUNTIME_ROLE", "worker")
os.environ.setdefault("WORKER_MODE", "external")

from agent_platform.api.app import create_application


async def main() -> None:
    app = create_application()
    async with app.router.lifespan_context(app):
        await asyncio.Event().wait()


if __name__ == "__main__":
    asyncio.run(main())
