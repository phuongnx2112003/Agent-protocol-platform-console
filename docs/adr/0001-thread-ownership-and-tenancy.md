# ADR 0001: Thread ownership and tenancy

## Context

Conversation events and runtime state are addressed by a client-supplied thread ID. A
permission such as `playground:use` is not sufficient to decide which user may read,
stream, cancel, or delete that thread.

## Decision

Persist thread ownership in PostgreSQL. Every thread has an owner user ID and an
optional tenant ID during the migration period. Thread access is checked server-side
before conversation and A2UI operations. Client context is never trusted as identity.

## Consequences

Thread listing is durable and authorization-aware. Existing locally generated IDs are
accepted temporarily for compatibility, but new clients should create threads through
`POST /api/v1/threads`.

## Migration strategy

Deploy the thread table and access checks first, then migrate frontend creation and
backfill tenant membership before making tenant ID mandatory.
