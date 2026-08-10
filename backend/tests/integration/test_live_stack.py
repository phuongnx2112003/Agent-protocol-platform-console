from __future__ import annotations

import json
import os
import time
from collections.abc import Iterator

import httpx
import pytest

BASE_URL = os.getenv("INTEGRATION_API_URL", "http://api-test:8000")
ADMIN_USERNAME = os.getenv("INTEGRATION_ADMIN_USERNAME", "integration-admin")
ADMIN_PASSWORD = os.getenv("INTEGRATION_ADMIN_PASSWORD", "IntegrationAdminPassword123!")

pytestmark = [
    pytest.mark.integration,
    pytest.mark.skipif(
        os.getenv("RUN_INTEGRATION_TESTS") != "1",
        reason="Set RUN_INTEGRATION_TESTS=1 and start docker-compose.integration.yml",
    ),
]


def wait_until_ready(timeout: float = 120) -> None:
    deadline = time.monotonic() + timeout
    last_error: Exception | None = None
    while time.monotonic() < deadline:
        try:
            response = httpx.get(f"{BASE_URL}/ready", timeout=3)
            if response.status_code == 200 and response.json().get("status") == "ready":
                return
        except Exception as exc:  # pragma: no cover - diagnostic loop
            last_error = exc
        time.sleep(1)
    raise RuntimeError(f"API did not become ready: {last_error}")


@pytest.fixture(scope="session")
def client() -> Iterator[httpx.Client]:
    wait_until_ready()
    with httpx.Client(base_url=BASE_URL, timeout=30) as value:
        yield value


def login(client: httpx.Client, username: str, password: str) -> tuple[str, dict]:
    response = client.post("/api/v1/auth/login", json={"username": username, "password": password})
    assert response.status_code == 200, response.text
    body = response.json()
    return body["access_token"], body["user"]


def auth(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def stream_until(
    client: httpx.Client,
    thread_id: str,
    token: str,
    target_event: str,
) -> list[dict]:
    events: list[dict] = []
    with client.stream(
        "GET",
        f"/api/v1/threads/{thread_id}/events?replay=true",
        headers=auth(token),
        timeout=60,
    ) as stream:
        assert stream.status_code == 200, stream.text
        current_data: list[str] = []
        for line in stream.iter_lines():
            if line.startswith("data:"):
                current_data.append(line[5:].strip())
            elif not line and current_data:
                event = json.loads("".join(current_data))
                current_data.clear()
                events.append(event)
                if event["event_type"] == target_event:
                    break
    return events


def test_security_rbac_audit_metrics_and_agent_run(client: httpx.Client) -> None:
    admin_token, admin = login(client, ADMIN_USERNAME, ADMIN_PASSWORD)
    assert admin["role"] == "admin"
    assert "agents:delete" in admin["permissions"]

    viewer_username = f"integration-viewer-{int(time.time())}"
    created = client.post(
        "/api/v1/admin/users",
        headers=auth(admin_token),
        json={
            "username": viewer_username,
            "password": "IntegrationViewerPassword123!",
            "display_name": "Integration Viewer",
            "email": None,
            "role": "viewer",
        },
    )
    assert created.status_code == 201, created.text

    viewer_token, viewer = login(
        client,
        viewer_username,
        "IntegrationViewerPassword123!",
    )
    assert viewer["role"] == "viewer"

    definitions_response = client.get("/api/v1/admin/agents", headers=auth(admin_token))
    assert definitions_response.status_code == 200
    definitions = definitions_response.json()
    source = next(item for item in definitions if item["agent_id"] == "default")
    definition = json.loads(json.dumps(source))
    definition.update(
        {
            "agent_id": "integration-agent",
            "version": 1,
            "name": "Integration Agent",
            "description": "Created by the live Docker integration test.",
            "tool_names": ["emit_a2ui"],
            "middleware": [],
            "subagents": [],
            "registered_subagent_names": [],
            "skills": [],
            "memory": [],
            "permissions": [],
            "backend": {"kind": "state"},
            "interrupt_on": {},
            "response_format": None,
            "store_name": None,
            "cache_name": None,
            "seed_files": [],
            "model": {
                "adapter": "openai_compatible",
                "model_name": "integration-model",
                "base_url": "http://fake-llm:8080/v1",
                "api_key_secret": "INTEGRATION_LLM_API_KEY",
                "timeout_seconds": 30,
                "max_retries": 0,
                "temperature": 0,
                "extra": {},
            },
        }
    )

    forbidden = client.put(
        "/api/v1/admin/agents/integration-agent/1",
        headers=auth(viewer_token),
        json={"definition": definition, "overwrite": False},
    )
    assert forbidden.status_code == 403
    assert forbidden.json()["error"]["code"] == "AUTH_FORBIDDEN"

    saved = client.put(
            "/api/v1/admin/agents/integration-agent/1",
            headers=auth(admin_token),
            json={"definition": definition, "overwrite": True},
    )
    assert saved.status_code == 200, saved.text

    logs = client.get(
        "/api/v1/admin/audit-logs",
        headers=auth(admin_token),
        params={"action": "agent.save", "resource_type": "agent_definition"},
    )
    assert logs.status_code == 200, logs.text
    assert any(item["resource_id"] == "integration-agent:v1" for item in logs.json())

    metrics = client.get("/metrics", headers=auth(admin_token))
    assert metrics.status_code == 200
    assert "agent_platform_http_requests_total" in metrics.text
    assert "agent_platform_config_operations_total" in metrics.text

    scraper_metrics = client.get(
        "/metrics",
        headers={"Authorization": "Bearer integration-prometheus-token-long-enough"},
    )
    assert scraper_metrics.status_code == 200
    assert "agent_platform_http_requests_total" in scraper_metrics.text

    thread_id = f"integration-{int(time.time())}"
    submitted = client.post(
        f"/api/v1/threads/{thread_id}/messages",
        headers=auth(admin_token),
        json={
            "content": "Return a short integration response.",
            "mode": "auto",
            "agent_id": "integration-agent",
            "agent_version": 1,
            "context": {"user_id": admin["id"], "tenant_id": "integration"},
        },
    )
    assert submitted.status_code in {200, 202}, submitted.text

    event_types: list[str] = []
    answer = ""
    with client.stream(
        "GET",
        f"/api/v1/threads/{thread_id}/events?last_event_id=0-0",
        headers=auth(admin_token),
        timeout=60,
    ) as stream:
        assert stream.status_code == 200, stream.text
        current_data: list[str] = []
        for line in stream.iter_lines():
            if line.startswith("data:"):
                current_data.append(line[5:].strip())
            elif not line and current_data:
                event = json.loads("".join(current_data))
                current_data.clear()
                event_types.append(event["event_type"])
                if event["event_type"] == "message_chunk":
                    answer += str(event["payload"].get("content") or "")
                if event["event_type"] in {"run_completed", "run_failed"}:
                    break

    assert "run_started" in event_types
    assert "run_completed" in event_types
    assert "Integration response completed." in answer

    # Full Human-in-the-loop E2E: model emits request_user_input, the API
    # publishes the A2UI surface and interrupts, then an action resumes the
    # same LangGraph checkpoint and completes the run.
    a2ui_thread = f"integration-a2ui-{int(time.time())}"
    started = client.post(
        f"/api/v1/threads/{a2ui_thread}/messages",
        headers=auth(admin_token),
        json={
            "content": "E2E_A2UI_INTERRUPT",
            "mode": "auto",
            "agent_id": "integration-agent",
            "agent_version": 1,
        },
    )
    assert started.status_code in {200, 202}, started.text
    first_events = stream_until(client, a2ui_thread, admin_token, "user_input_requested")
    request_event = next(
        item for item in first_events if item["event_type"] == "user_input_requested"
    )
    a2ui_event = next(item for item in first_events if item["event_type"] == "a2ui_message")
    surface_id = a2ui_event["payload"]["message"]["createSurface"]["surfaceId"]
    run_id = request_event["run_id"]

    action = client.post(
        f"/api/v1/threads/{a2ui_thread}/a2ui/actions",
        headers=auth(admin_token),
        json={
            "message": {
                "version": "v0.9.1",
                "action": {
                    "name": "submit_clarification",
                    "surfaceId": surface_id,
                    "sourceComponentId": "submit",
                    "timestamp": "2026-07-18T00:00:00Z",
                    "context": {},
                },
            },
            "data_model": {"choice": "approved"},
            "agent_id": "integration-agent",
            "agent_version": 1,
            "target_run_id": run_id,
        },
    )
    assert action.status_code == 202, action.text
    assert action.json()["action"] == "run_started"

    resumed_events = stream_until(client, a2ui_thread, admin_token, "run_completed")
    assert any(item["event_type"] == "a2ui_action_received" for item in resumed_events)
    history = client.get(f"/api/v1/threads/{a2ui_thread}/history", headers=auth(admin_token))
    assert history.status_code == 200
    history_types = [item["event_type"] for item in history.json()]
    assert "user_input_requested" in history_types
    assert history_types.count("run_completed") == 1

    deleted_thread = client.delete(
        f"/api/v1/threads/{a2ui_thread}",
        headers=auth(admin_token),
    )
    assert deleted_thread.status_code == 204
    deleted_history = client.get(
        f"/api/v1/threads/{a2ui_thread}/history",
        headers=auth(admin_token),
    )
    # Deleted threads are soft-deleted in PostgreSQL and must no longer be
    # addressable through the conversation API.
    assert deleted_history.status_code == 404

    deleted = client.delete(
        "/api/v1/admin/agents/integration-agent/1",
        headers=auth(admin_token),
    )
    assert deleted.status_code == 200, deleted.text
