# ADR 0003: Message idempotency

`(thread_id, client_message_id)` is the idempotency key for message submission. The
durable message record and an outbox record will be written in one database transaction;
Redis dispatch is retried from the outbox.
