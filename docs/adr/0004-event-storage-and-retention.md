# ADR 0004: Event storage and retention

Redis Streams remain the realtime delivery buffer. PostgreSQL stores durable thread
metadata and finalized conversation records. History APIs must paginate, and Redis
retention is explicit rather than being the only long-term conversation store.
