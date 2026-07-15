from __future__ import annotations

from prometheus_client import Counter, Gauge, Histogram

HTTP_REQUESTS = Counter(
    "agent_platform_http_requests_total",
    "Total HTTP requests",
    ["method", "route", "status"],
)
HTTP_REQUEST_DURATION = Histogram(
    "agent_platform_http_request_duration_seconds",
    "HTTP request latency",
    ["method", "route"],
)
CONFIG_OPERATIONS = Counter(
    "agent_platform_config_operations_total",
    "Configuration operations",
    ["operation", "resource", "outcome"],
)
CONFIG_LOCK_CONTENTION = Counter(
    "agent_platform_config_lock_contention_total",
    "Configuration write lock contention",
)
AUTH_OPERATIONS = Counter(
    "agent_platform_auth_operations_total",
    "Authentication operations",
    ["operation", "outcome"],
)
ACTIVE_AGENT_RUNS = Gauge(
    "agent_platform_active_agent_runs",
    "Agent runs currently active in this process",
)
AGENT_RUNS = Counter(
    "agent_platform_agent_runs_total",
    "Agent runs by outcome",
    ["agent_id", "outcome"],
)

AGENT_RUN_DURATION = Histogram(
    "agent_platform_agent_run_duration_seconds",
    "Agent run duration by agent and outcome",
    ["agent_id", "outcome"],
)
AUDIT_OPERATIONS = Counter(
    "agent_platform_audit_operations_total",
    "Audit persistence operations",
    ["action", "outcome"],
)
