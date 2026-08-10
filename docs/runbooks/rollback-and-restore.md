# Migration rollback and restore

1. Put API instances into maintenance mode and drain workers before a rollback.
2. Take and verify a PostgreSQL backup before running schema migrations.
3. Apply `alembic downgrade <revision>` only for migrations whose downgrade is documented as safe; otherwise restore a tested snapshot.
4. Restore PostgreSQL first, then Redis coordination data only when its retention window still applies.
5. Start workers before reopening API traffic and verify `/ready`, run queue depth and orphan count.
6. Replay only idempotent outbox/tool operations. Reconcile non-idempotent operations manually.
