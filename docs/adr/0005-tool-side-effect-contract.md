# ADR 0005: Tool side-effect contract

Tool execution receives a stable operation ID. Read-only and idempotent operations may
be retried; non-idempotent operations require an explicit downstream idempotency
contract or a manual recovery decision. The platform does not claim exactly-once
execution from checkpointing alone.
