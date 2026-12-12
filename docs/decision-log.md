# FlowBridge Decision Log

One concise entry per architectural choice and its rationale.

1. **Contract-first Pydantic models exported to JSON Schema** (`backend/app/contracts/` -> `contracts/`): Keeps API validation, engine types, and the frontend node catalog (`GET /api/node-types`) synchronized from one source of truth via `backend/scripts/export_contracts.py`.
2. **DAG-only execution with Kahn's topological order** (`backend/app/contracts/validation.py`, `backend/app/engine/runner.py`): Rejecting cycles and unreachable nodes at save time keeps v1 execution deterministic and makes branch skipping straightforward.
3. **Immutable workflow snapshot per execution** (`ExecutionRecord.definition_snapshot`): Editing or saving a workflow never mutates in-flight runs.
4. **Atomic `queued -> running` claim in Celery worker** (`backend/app/worker.py`): A conditional SQL `UPDATE ... WHERE status = 'queued' RETURNING` guarantees duplicate Celery deliveries cannot execute the same run twice.
5. **Path-only `{{ }}` expression resolver** (`backend/app/engine/expressions.py`): Supports `item`, `items`, `trigger`, `nodes`, and `execution` paths without `eval` or arbitrary code execution.
6. **Per-owner Fernet credential encryption** (`backend/app/credentials.py`): Encrypts `smtp` and `mcp_auth` secrets at rest using a key derived from `FLOWBRIDGE_SECRET_KEY`; API responses never expose plaintext secrets.
7. **DNS-pinned SSRF protection with explicit operator override** (`backend/app/nodes/builtin.py`): `HttpRequestNode` resolves hostnames, rejects non-public IP answers, pins the validated IP with `Host` and TLS SNI headers, disables redirects, and only allows private targets when `FLOWBRIDGE_ALLOW_PRIVATE_URLS=true`.
8. **Streamable HTTP and SSE-only MCP integration** (`backend/app/mcp_client.py`): Uses the official `mcp` Python SDK over HTTP transports and caches tool schemas in PostgreSQL; `stdio` is excluded so workers never spawn arbitrary local subprocesses.
9. **Save and run-start reference validation** (`backend/app/main.py`): `POST /workflows`, `PUT /workflows/{id}`, and `POST /workflows/{id}/run` validate static `credential_id`, `server_id`, and `tool_name` references before persisting or queueing, returning structured `WORKFLOW_VALIDATION_ERROR` issues with `node_id`.
10. **Bounded payload and output sizes** (`backend/app/main.py`, `backend/app/nodes/builtin.py`, `backend/app/engine/runner.py`): Caps webhook bodies at 1 MiB (`413`), HTTP node responses at 2 MiB default, and engine output envelopes at 256 KiB default (`meta.truncated = true`) to protect PostgreSQL JSONB storage and worker memory.
