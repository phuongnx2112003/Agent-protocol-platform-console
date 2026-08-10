# Production readiness checklist

## Required before multi-user production

- [ ] Run migrations through `0008_agent_runs` with backup and restore validation.
- [ ] Configure non-default JWT and data-encryption keys.
- [ ] Configure HTTPS public URL and secure refresh cookie.
- [ ] Use A2A bearer authentication or disable A2A.
- [ ] Deploy API and worker as separate services.
- [ ] Verify run lease/orphan alerts and queue recovery policy.
- [ ] Enable required CI security checks and branch protection.
- [ ] Run cross-user authorization, restart, Redis outage, and SSE reconnect tests.
- [ ] Verify MCP filesystem is disabled unless explicitly approved.
- [ ] Verify ZIP extraction limits and non-root container execution.

## Current implementation caveat

The durable run table records leases and orphan state, but the external worker
dispatcher and automatic resume policy still require deployment-specific validation.
Do not claim zero-loss execution until those chaos tests pass.
