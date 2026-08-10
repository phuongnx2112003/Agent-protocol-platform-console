from __future__ import annotations


def active_run_key(thread_id: str) -> str:
    return f"agent:thread:{thread_id}:active"


def pending_turns_key(thread_id: str) -> str:
    return f"agent:thread:{thread_id}:pending_turns"


def queue_status_key(thread_id: str) -> str:
    return f"agent:thread:{thread_id}:queue_status"


def failed_turn_key(thread_id: str) -> str:
    return f"agent:thread:{thread_id}:failed_turn"


def thread_agent_binding_key(thread_id: str) -> str:
    return f"agent:thread:{thread_id}:agent_binding"


def events_stream_key(thread_id: str) -> str:
    return f"agent:thread:{thread_id}:events"


def thread_start_lock_key(thread_id: str) -> str:
    return f"agent:thread:{thread_id}:start_lock"


def worker_commands_key(owner_id: str) -> str:
    return f"agent:worker:{owner_id}:commands"


def worker_heartbeat_key(owner_id: str) -> str:
    return f"agent:worker:{owner_id}:heartbeat"


RUN_REQUESTS_STREAM_KEY = "agent:runs:requested"
RUN_REQUESTS_GROUP = "agent-workers"


CHECKPOINTER_SETUP_LOCK_KEY = "agent:checkpointer:setup_lock"
CHECKPOINTER_READY_KEY = "agent:checkpointer:ready"

POSTGRES_STORE_SETUP_LOCK_KEY = "agent:postgres_store:setup_lock"
POSTGRES_STORE_READY_KEY = "agent:postgres_store:ready"
