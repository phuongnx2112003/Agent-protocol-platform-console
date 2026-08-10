# ADR 0002: External worker runtime

Agent execution must not depend on the FastAPI process lifecycle. Production execution
will move to a dedicated worker service with durable dispatch, leases, fencing, and
explicit orphan recovery. Embedded execution remains a development/test mode.
