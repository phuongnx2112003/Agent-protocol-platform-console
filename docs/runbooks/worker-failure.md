# Worker failure and orphan recovery

1. Confirm `agent_runs` status, `heartbeat_at`, owner and run event stream.
2. Do not blindly retry a run that may have called a non-idempotent external tool.
3. For a safe read-only/idempotent run, use the queue `retry_failed` action after checking the checkpoint and failure detail.
4. For non-idempotent operations, reconcile the external operation ID first; either mark the result complete or explicitly skip the failed turn.
5. Verify the replacement worker consumes `agent:runs:requested` and that no pending consumer-group entries remain.
6. Record the incident with thread ID, run ID, operation ID and Redis/PostgreSQL timestamps.
