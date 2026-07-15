# Validation report

Validation date: 2026-07-15

## Checks executed

```text
PYTHONPATH=src python -m compileall -q src tests
PYTHONPATH=src pytest -q
JSON schema parsing for configs/agents/*.json
Python source line-length scan with maximum 100 characters
```

Results:

```text
compileall: passed
pytest: 18 passed, 4 skipped
agent JSON parsing: passed
line-length scan: 0 violations
```

The skipped integration tests require a complete, healthy installation of the
pinned Deep Agents/protocol SDK stack. The artifact-build environment contained
an incomplete Deep Agents installation (`deepagents.profiles` was absent), so
worker integration tests were skipped rather than reported as successful.

## Not executed in the build environment

- Full Docker Compose startup.
- Redis and PostgreSQL integration.
- Real model requests against OpenAI, Ollama, or another compatible endpoint.
- Live MCP server initialization and tool invocation.
- End-to-end A2A JSON-RPC exchange.
- End-to-end AG-UI stream and browser-driven A2UI actions.
- Ruff execution; the executable was not installed in the build environment.

Run after installing dependencies:

```bash
pip install -e '.[dev]'
ruff check src tests
pytest -q
cp .env.example .env
docker compose up --build
```


## Rebuilt reasoning and durability validation

- Backend Ruff: passed.
- Backend Pytest: 39 passed.
- Python compileall: passed.
- A2A default task store: DatabaseTaskStore.
- In-memory A2A store: rejected unless explicitly opted in.
- Reasoning normalization: custom and standard content-block tests passed.
