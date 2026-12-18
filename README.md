# FlowBridge

FlowBridge is a self-hosted visual workflow automation platform with native Model Context Protocol (MCP) integration, built with FastAPI, Celery, Redis, PostgreSQL, React Flow, and Docker Compose.

## Features

* **Visual DAG Workflow Editor**: Build, validate, save (with optimistic locking), export, and import workflows on a React Flow canvas.
* **Built-in Nodes**: `manual_trigger`, `webhook`, `http_request`, `data_processing` (`set`, `pick`, `rename`, `parse_json`), `condition` (`true` / `false` branching), `send_email` (SMTP / STARTTLS / SSL), and `mcp_tool`.
* **Safe Path-Only Expressions**: Reference `{{ item.* }}`, `{{ items }}`, `{{ trigger.* }}`, `{{ nodes.<id>.items }}`, and `{{ execution.id }}` without `eval` or arbitrary code execution.
* **MCP Integration (Streamable HTTP & SSE)**: Connect remote MCP servers with optional encrypted `mcp_auth` credentials, cache tool JSON Schemas to generate argument forms, show last-refreshed timestamps, and auto-refresh once on unknown-tool misses (`stdio` is intentionally unsupported).
* **Reliable Background Execution**: Celery workers atomically claim `queued -> running` runs from immutable workflow snapshots, record per-attempt `node_runs`, support retries/timeouts, support cooperative **Cancel run** between nodes (`POST /api/executions/{id}/cancel`), and prune expired finished runs on a Celery Beat retention schedule.
* **Webhook Triggers**: Per-workflow rotatable secret tokens (`/api/hooks/{token}`), active/paused toggle, 1 MiB body limit (`413`), and `Idempotency-Key` deduplication.
* **Portable Export & Import**: Export workflows (`GET /api/workflows/{id}/export`) with credential and MCP server UUIDs stripped to names; import (`POST /api/workflows/import`) with `workflow.schema.json` validation and owned-name resolution.
* **Security Hardening**: GitHub OAuth session auth, CSRF `Origin`/`Referer` enforcement against `FRONTEND_URL`, configurable per-IP rate limiting (Redis with in-memory fallback), Fernet-encrypted credentials at rest, DNS-pinned SSRF blocking for HTTP & MCP URLs (including Docker/private hostnames unless `FLOWBRIDGE_ALLOW_PRIVATE_URLS=true`), and production startup refusal on missing/default `FLOWBRIDGE_SECRET_KEY`.

## UI

FlowBridge ships with an original Light / Dark / System workflow-builder interface built with React 18, `@xyflow/react`, self-hosted Inter Variable & JetBrains Mono fonts, a `Ctrl/Cmd+K` command palette, drag-and-drop node library, resizable node inspector, and live on-canvas execution tracking. See [`docs/ui-design.md`](docs/ui-design.md) for tokens, shortcuts, and component guidelines.

| Visual Workflow Editor (Dark) | Workflows Dashboard (Light) | Execution Timeline & Data Viewer (Dark) |
|---|---|---|
| ![FlowBridge Editor](docs/screenshots/editor-dark.png) | ![FlowBridge Home](docs/screenshots/home-light.png) | ![FlowBridge Run Details](docs/screenshots/run-dark.png) |

## Architecture

```mermaid
flowchart LR
    User["Browser (React + Vite)"] -->|"HTTPS / HTTP :5173"| Frontend["Frontend (Nginx)"]
    Ext["External Webhook Caller"] -->|"/api/hooks/{token}"| Frontend
    Frontend -->|"/api/* proxy"| API["FastAPI API :8000"]
    API <-->|"Sessions, Workflows, Runs, Encrypted Creds"| Postgres[("PostgreSQL 16 (internal)")]
    API -->|"Enqueue tasks & Rate limits"| Redis[("Redis 7 AOF (internal)")]
    API -->|"GitHub OAuth"| GitHub["GitHub OAuth API"]
    API -->|"MCP tools/list"| MCP["Remote MCP Servers (HTTP/SSE)"]
    Redis -->|"Broker"| Worker["Celery Worker + Beat"]
    Worker <-->|"Claim runs, Cancellation check, Retention cleanup"| Postgres
    Worker -->|"DNS-pinned HTTP(S)"| ExternalHTTP["External HTTP APIs"]
    Worker -->|"SMTP / STARTTLS / SSL"| SMTP["SMTP / Mailpit"]
    Worker -->|"MCP tools/call"| MCP
```

## Repository Layout

```text
backend/
  app/
    main.py                 FastAPI bootstrap, middleware, error handlers
    routers/                Domain routers (auth, workflows, executions, credentials, mcp, webhooks, health)
    contracts/              Pydantic v2 contracts & DAG validator (single source of truth)
    engine/                 Pure-Python topological runner & path-only expression resolver
    nodes/                  BaseNode interface & built-in node implementations
    mcp_client.py           Official MCP SDK adapter (Streamable HTTP & SSE only)
    url_safety.py           Shared DNS-pinned SSRF & Docker/private host blocker
    rate_limit.py           Configurable per-IP fixed-window limiter (Redis + memory fallback)
    csrf.py                 Origin/Referer CSRF middleware
    credentials.py          Per-owner Fernet credential encryption
    worker.py               Celery worker task & Beat retention cleanup
    config.py               Centralized env configuration & startup safety checks
  migrations/               Alembic database migrations
  scripts/export_contracts.py
  tests/                    Pytest unit, integration, authz, OAuth, MCP, and worker tests
contracts/                  Generated JSON Schemas, node catalog, and example workflows
db/schema.sql               PostgreSQL reference schema
docs/                       Contracts, API spec, architecture notes, decision log
frontend/
  src/
    App.jsx                 Auth gate & workflow dashboard
    WorkflowEditor.jsx      Workflow editor composition
    editor/                 Toolbar, canvas, inspector, MCP panel, dialogs, state hook
    RunPage.jsx             Live-polling execution viewer with Cancel run support
    __tests__/              Vitest + React Testing Library UI tests
scripts/e2e_compose.py      Docker Compose end-to-end webhook smoke test
```

## Run the Stack (macOS & Linux)

### Prerequisites

* **macOS**: Install [Docker Desktop](https://www.docker.com/products/docker-desktop/) (or Colima / OrbStack with the Compose v2 plugin) and make sure the Docker daemon is running.
* **Linux**: Install Docker Engine and the Compose v2 plugin (`docker compose version`). Add your user to the `docker` group (or prefix commands with `sudo`).

### Start the Stack

From the repository root:

```bash
cp .env.example .env
# Generate a strong FLOWBRIDGE_SECRET_KEY and set POSTGRES_PASSWORD in .env:
python3 -c 'import secrets; print(secrets.token_urlsafe(48))'

docker compose build
docker compose up -d --wait
docker compose ps
```

To also start a local Mailpit inbox at <http://localhost:8025> for testing **Send Email** nodes (SMTP host `mailpit`, port `1025`, STARTTLS off):

```bash
docker compose --profile demo up --build -d --wait
```

The API applies Alembic migrations automatically during startup. Once healthy:

* Frontend: <http://localhost:5173>
* API health: <http://localhost:8000/health>

Long-running services (`frontend`, `api`, `worker`, `redis`, `postgres`) use `restart: unless-stopped`. PostgreSQL (`postgres_data`) and Redis with append-only persistence (`redis_data`) remain on the internal Compose network and are never published to the host.

Stop services while keeping stored data:

```bash
docker compose down
```

### Wiping Volumes When Changing the Database Password

PostgreSQL only initializes `POSTGRES_USER`, `POSTGRES_PASSWORD`, and `POSTGRES_DB` when the `postgres_data` volume is empty. If you change `POSTGRES_PASSWORD` (or `POSTGRES_USER` / `POSTGRES_DB`) in `.env` after the stack has already started once, the API and worker will fail to authenticate until you either wipe the volumes or rotate the password in place:

* **Fresh reset (deletes all stored workflows, executions, credentials, and Redis AOF state):**

  ```bash
  docker compose down -v
  docker compose up --build -d --wait
  ```

* **Keep existing data (rotate password in place):** Update the role password inside PostgreSQL before editing `.env`, then recreate `api` and `worker`:

  ```bash
  docker compose exec postgres psql -U "${POSTGRES_USER:-flowbridge}" -d "${POSTGRES_DB:-flowbridge}" \
    -c "ALTER USER \"${POSTGRES_USER:-flowbridge}\" WITH PASSWORD 'your-new-password';"
  # Now update POSTGRES_PASSWORD in .env, then restart the app containers:
  docker compose up -d api worker
  ```

### End-to-End Compose Smoke Test

With the stack running:

```bash
python3 scripts/e2e_compose.py
```

## Environment Variables

Copy [.env.example](.env.example) to `.env`. All runtime limits and security policies have safe defaults:

| Variable | Default | Purpose |
|---|---|---|
| `FLOWBRIDGE_ENV` | `development` | Set to `production` when deploying; refuses startup if `FLOWBRIDGE_SECRET_KEY` is missing or default. |
| `FLOWBRIDGE_SECRET_KEY` | dev default | Strong random secret shared by API and worker for sessions and Fernet credential encryption. |
| `SESSION_COOKIE_SECURE` | `false` | Set `true` when serving over HTTPS. |
| `POSTGRES_USER` / `POSTGRES_PASSWORD` / `POSTGRES_DB` | `flowbridge` | PostgreSQL credentials and database name (URL-encode special characters in `DATABASE_URL` if needed). |
| `GITHUB_CLIENT_ID` / `GITHUB_CLIENT_SECRET` | _(empty)_ | GitHub OAuth App credentials. |
| `GITHUB_REDIRECT_URI` | `http://localhost:8000/api/auth/github/callback` | Must match the GitHub OAuth App callback URL exactly. |
| `FRONTEND_URL` | `http://localhost:5173` | Public frontend origin used for OAuth redirects and CSRF `Origin`/`Referer` checks. |
| `FLOWBRIDGE_FRONTEND_PORT` / `FLOWBRIDGE_API_PORT` / `FLOWBRIDGE_MAILPIT_PORT` | `5173` / `8000` / `8025` | Localhost host ports published by Compose. |
| `FLOWBRIDGE_ALLOW_PRIVATE_URLS` | `false` | Set `true` only for local dev/demo workflows targeting private-network or Docker HTTP/MCP endpoints. |
| `FLOWBRIDGE_BLOCKED_HOST_SUFFIXES` | `.local,.internal,.localhost,.localdomain,.home.arpa` | Hostname suffixes blocked when `FLOWBRIDGE_ALLOW_PRIVATE_URLS=false`. |
| `FLOWBRIDGE_RUN_TIMEOUT_SECONDS` | `3600` | Maximum total duration for a single workflow execution. |
| `FLOWBRIDGE_WEBHOOK_MAX_BODY_BYTES` | `1048576` | Maximum webhook request payload size (`413` above limit). |
| `FLOWBRIDGE_HTTP_MAX_RESPONSE_BYTES` | `2097152` | Maximum streamed HTTP Request node response size. |
| `FLOWBRIDGE_MAX_OUTPUT_BYTES` | `262144` | Maximum stored output envelope size per node before truncation. |
| `FLOWBRIDGE_MCP_CONNECT_TIMEOUT_SECONDS` | `20` | MCP HTTP/SSE connect timeout. |
| `FLOWBRIDGE_MCP_READ_TIMEOUT_SECONDS` | `60` | MCP HTTP/SSE read timeout. |
| `FLOWBRIDGE_MCP_ERROR_MAX_CHARS` | `500` | Maximum characters kept from MCP tool-reported errors. |
| `FLOWBRIDGE_RATE_LIMIT_ENABLED` | `true` | Enable or disable per-IP rate limiting. |
| `FLOWBRIDGE_RATE_LIMIT_STORAGE` | `auto` | `auto` (Redis with in-memory fallback), `redis`, or `memory`. |
| `FLOWBRIDGE_TRUST_PROXY_HEADERS` | `false` | Set `true` only behind a trusted reverse proxy setting `X-Forwarded-For` / `X-Real-IP`. |
| `FLOWBRIDGE_RATE_LIMIT_AUTH_LOGIN` | `30/minute` | Per-IP rate limit on `GET /api/auth/github/login`. |
| `FLOWBRIDGE_RATE_LIMIT_AUTH_CALLBACK` | `30/minute` | Per-IP rate limit on `GET /api/auth/github/callback`. |
| `FLOWBRIDGE_RATE_LIMIT_WORKFLOW_RUN` | `60/minute` | Per-IP rate limit on `POST /api/workflows/{id}/run`. |
| `FLOWBRIDGE_RATE_LIMIT_WEBHOOK` | `120/minute` | Per-IP rate limit on `/api/hooks/{token}`. |
| `FLOWBRIDGE_CSRF_ORIGIN_CHECK` | `true` | Enforce `Origin`/`Referer` validation on cookie-authenticated `/api` mutations (excluding `/api/hooks/*`). |
| `FLOWBRIDGE_ALLOWED_ORIGINS` | _(empty)_ | Optional comma-separated extra origins allowed alongside `FRONTEND_URL`. |
| `FLOWBRIDGE_EXECUTION_RETENTION_DAYS` | `30` | Delete finished executions and `node_runs` older than N days (`0` disables). |
| `FLOWBRIDGE_RETENTION_CLEANUP_INTERVAL_SECONDS` | `86400` | Celery Beat interval between retention cleanup runs. |
| `FLOWBRIDGE_RETENTION_BATCH_SIZE` | `500` | Maximum expired executions deleted per transaction batch. |

## Development & Testing

```bash
# Backend tests + coverage gate (>= 85%)
cd backend
python -m venv .venv && source .venv/bin/activate     # Windows: .venv\Scripts\activate
pip install -r requirements.txt
python -m pytest -q --cov=app --cov-fail-under=85

# Regenerate contracts after editing backend/app/contracts/
python scripts/export_contracts.py

# Frontend lint, unit tests, and production build
cd ../frontend
npm ci
npm run lint
npm test
npm run build
```

GitHub Actions (`.github/workflows/ci.yml`) runs three jobs on every push and PR: backend tests with an 85% coverage gate, frontend lint/test/build, and a full Docker Compose E2E job (`docker compose build`, `docker compose up -d --wait`, `python scripts/e2e_compose.py`, logs on failure, and `docker compose down -v`).

## Self-Hosting Checklist

1. Set `FLOWBRIDGE_ENV=production`, a strong unique `FLOWBRIDGE_SECRET_KEY` (identical on `api` and `worker`), and strong `POSTGRES_PASSWORD`.
2. Serve behind TLS/HTTPS, set `SESSION_COOKIE_SECURE=true`, and set `FRONTEND_URL` and `GITHUB_REDIRECT_URI` to your public HTTPS URLs.
3. Keep `FLOWBRIDGE_ALLOW_PRIVATE_URLS=false` unless you explicitly need private-network HTTP/MCP targets.
4. Set `FLOWBRIDGE_TRUST_PROXY_HEADERS=true` only when a trusted reverse proxy strips/rewrites `X-Forwarded-For`.
5. Back up the `postgres_data` volume regularly; workflow definitions, execution history, and encrypted credentials are stored there.

## Demo Workflow

A self-contained example workflow is available in [contracts/examples/04-order-triage-demo.json](contracts/examples/04-order-triage-demo.json) (import it directly with the **Import** button in the editor):

1. **Manual Trigger** with sample data `{"order":{"id":"ORD-1042","customer":"Ava","total":1250}}`.
2. **Data Processing** (`set`) with fields `order_id: {{ item.order.id }}`, `customer: {{ item.order.customer }}`, and `total: {{ item.order.total }}`.
3. **Condition** with left `{{ item.total }}`, operator `gt`, and right `1000`.
4. **true** branch sets `priority: review`; **false** branch sets `priority: standard`.

See [docs/00-contracts.md](docs/00-contracts.md), [docs/api-contract.md](docs/api-contract.md), [docs/architecture.md](docs/architecture.md), and [docs/decision-log.md](docs/decision-log.md) for full technical specifications.
