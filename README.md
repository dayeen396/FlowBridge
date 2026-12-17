# FlowBridge

A visual workflow automation platform with MCP integration, built for SPL-2 (IIT, University of Dhaka).

## Build plan

| Step | Deliverable | Status |
|---|---|---|
| 0 | Contracts: workflow JSON, data envelope, node interface, DB schema, API draft | **done (this delivery)** |
| 1 | Docker Compose skeleton: frontend, api, worker, redis, postgres, migrations | **done** |
| 2 | Workflow engine (pure Python) with the first nodes | **done** |
| 3 | API plus queue plus GitHub auth | **done** |
| 4 | React Flow editor and run viewer | **done** |
| 5 | Webhook delivery, idempotency, email | **done** |
| 6 | MCP integration | **done** |
| 7 | Hardening and docs | **done** |

## What is in Step 0

```
docs/00-contracts.md        the contracts, read this first
docs/api-contract.md        REST API draft
contracts/                  generated JSON Schemas, node catalog, 4 example workflows
db/schema.sql               PostgreSQL reference schema
backend/app/contracts/      Pydantic models (source of truth), graph validator
backend/app/nodes/base.py   BaseNode, NodeContext, node registry
backend/tests/              pytest contract, API, and engine coverage
```

## Run the tests

```bash
# Backend (unit/integration + 85% coverage gate)
cd backend
python -m venv .venv && source .venv/bin/activate     # Windows: .venv\Scripts\activate
pip install -r requirements.txt
python -m pytest -q --cov=app --cov-fail-under=85

# Frontend (ESLint, Vitest + React Testing Library, Vite build)
cd ../frontend
npm ci
npm run lint
npm test
npm run build
```

The in-memory engine and its pytest-only tests are in `backend/app/engine/` and `backend/tests/test_engine.py`.
The engine validates workflow JSON, executes registered nodes in topological order, passes `Envelope` outputs
along active edges, and records in-memory node results and skipped states. The first implementation includes
manual/webhook triggers, data processing, conditions, and HTTP requests; database persistence remains for the API/worker steps.
Run just the engine tests with `python -m pytest tests/test_engine.py` from `backend/`.

After editing anything in `backend/app/contracts/`, regenerate the shared files:

```bash
python scripts/export_contracts.py
```

## Run the stack (macOS & Linux)

### Prerequisites
* **macOS**: Install [Docker Desktop](https://www.docker.com/products/docker-desktop/) (or Colima / OrbStack with the Compose v2 plugin) and make sure the Docker daemon is running.
* **Linux**: Install Docker Engine and the Compose v2 plugin (`docker compose version`). Add your user to the `docker` group (or prefix commands with `sudo`).

### Start the stack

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

The first API startup applies the Alembic migrations before serving requests. Once healthy:

* Frontend: <http://localhost:5173>
* API health: <http://localhost:8000/health>

The Compose stack includes the React/Vite frontend, FastAPI API, Celery worker, Redis broker (with append-only persistence on the `redis_data` named volume), and PostgreSQL database (`postgres_data` named volume). Long-running services use `restart: unless-stopped`. PostgreSQL and Redis remain on the internal Compose network and are never published to the host.
The local database credentials in `compose.yaml` are development defaults; configure `POSTGRES_USER`, `POSTGRES_PASSWORD`,
and `POSTGRES_DB` for your environment.
If a custom database password contains URL-reserved characters, also set `DATABASE_URL` with URL-encoded credentials.
Set `FLOWBRIDGE_FRONTEND_PORT` or `FLOWBRIDGE_API_PORT` if the default host ports are already in use.

For GitHub sign-in, register an OAuth App with callback URL
`http://localhost:8000/api/auth/github/callback`, then configure `GITHUB_CLIENT_ID`,
`GITHUB_CLIENT_SECRET`, and a strong `FLOWBRIDGE_SECRET_KEY` in your local `.env` file.
For production, set `FLOWBRIDGE_ENV=production`, use HTTPS, set `SESSION_COOKIE_SECURE=true`, and configure the public callback
and `FRONTEND_URL`. Startup refuses to boot in `production` if `FLOWBRIDGE_SECRET_KEY` is missing or left at a default value.

Stop the services while keeping data:

```bash
docker compose down
```

### Wiping volumes when changing the database password

PostgreSQL only initializes `POSTGRES_USER`, `POSTGRES_PASSWORD`, and `POSTGRES_DB` when the `postgres_data` volume is empty. If you change `POSTGRES_PASSWORD` (or `POSTGRES_USER` / `POSTGRES_DB`) in `.env` after the stack has already started once, the API and worker will fail to authenticate until you either wipe the volumes or alter the password in place:

* **Fresh reset (deletes all stored workflows, executions, credentials, and Redis AOF state):**

  ```bash
  docker compose down -v
  docker compose up --build -d --wait
  ```

* **Keep existing data (rotate password in place):** Update the role password inside PostgreSQL before editing `.env`, then recreate `api` and `worker`:

  ```bash
  docker compose exec postgres psql -U "${POSTGRES_USER:-flowbridge}" -d "${POSTGRES_DB:-flowbridge}" -c "ALTER USER \"${POSTGRES_USER:-flowbridge}\" WITH PASSWORD 'your-new-password';"
  # Now update POSTGRES_PASSWORD in .env, then restart the app containers:
  docker compose up -d api worker
  ```

To run the end-to-end webhook smoke test against a running Compose stack:

```bash
python3 scripts/e2e_compose.py
```

## Step 4 frontend

The editor is available at <http://localhost:5173> when the Compose stack is running. Sign in with the configured
GitHub OAuth app, create or open a workflow, add and connect nodes, edit node parameters in the inspector, and save
or run the workflow. Execution details are available at the run page; it refreshes every two seconds until the run
reaches a terminal status.

The frontend production bundle can be checked locally with `npm --prefix frontend ci` followed by
`npm --prefix frontend run build`.

## Step 5 triggers and reliability

Saved workflows with a Webhook trigger show a copyable URL in the editor. Rotate its token there to invalidate
the previous URL. Webhook requests must use the trigger's configured method; send `Idempotency-Key` to reuse
the original execution for a retried delivery. Duplicate Celery deliveries cannot claim an execution already
marked `running`.

Node retry and timeout settings are available in the node inspector. Total workflow time is capped by
`FLOWBRIDGE_RUN_TIMEOUT_SECONDS` (default 3600). Send Email nodes use an SMTP credential created from the
node inspector; credential secrets are encrypted with a key derived from `FLOWBRIDGE_SECRET_KEY` and are
never returned by the API. Configure the same secret key for the API and worker.

## Step 6 MCP integration

Open **MCP servers** in the workflow editor, add a server URL using Streamable HTTP or SSE, and optionally
provide a bearer token. FlowBridge connects and caches the server's tool names, descriptions, and input schemas.
Refresh the cache after the remote server changes its tools. Add an MCP Tool node, select the server and tool,
and configure the generated argument fields; the worker reconnects to the server to call the selected tool.

## Self-hosting

1. Install Docker Engine with the Compose plugin or Docker Desktop, then clone this repository.
2. Create a local environment file and replace the database password and secret:

   ```bash
   cp .env.example .env
   python3 -c 'import secrets; print(secrets.token_urlsafe(48))'
   ```

   Put the generated value in `FLOWBRIDGE_SECRET_KEY`. Keep this value stable and set the same value for the API
   and worker. It protects sessions and encrypts credentials.
3. Create a GitHub OAuth App with callback URL `http://localhost:8000/api/auth/github/callback`. Add its client ID
   and secret to `.env`. For remote hosting, set `GITHUB_REDIRECT_URI`, `FRONTEND_URL`, and
   `SESSION_COOKIE_SECURE=true` to the HTTPS URLs you serve.
4. Start the stack from the project root:

   ```bash
   docker compose up --build -d
   docker compose ps
   ```

   The API applies database migrations during startup. Open <http://localhost:5173>; health is at
   <http://localhost:8000/health>. Follow startup logs with `docker compose logs -f api worker`.
5. Sign in through GitHub, create a workflow, and run the demo described below. PostgreSQL and Redis stay on the
   internal Compose network. Change the host ports with `FLOWBRIDGE_FRONTEND_PORT` and `FLOWBRIDGE_API_PORT`.
6. Stop services with `docker compose down`. This preserves database data. To delete all stored data as well,
   run `docker compose down --volumes`.

Before exposing a host publicly, use strong unique database credentials and `FLOWBRIDGE_SECRET_KEY`, configure
HTTPS and secure cookies, and restrict access to ports 5173 and 8000 according to your deployment. Back up the
PostgreSQL volume regularly; workflow definitions, execution history, and encrypted credentials are stored there.

## Demo workflow

The complete graph is in [04-order-triage-demo.json](contracts/examples/04-order-triage-demo.json). It is
self-contained and needs no external services. In the editor, create these connected steps:

1. **Manual Trigger** with sample data `{"order":{"id":"ORD-1042","customer":"Ava","total":1250}}`.
2. **Data Processing** (`set`) with fields `order_id: {{ item.order.id }}`, `customer: {{ item.order.customer }}`,
   and `total: {{ item.order.total }}`.
3. **Condition** with left `{{ item.total }}`, operator `gt`, and right `1000`.
4. Connect the condition’s **true** output to a Data Processing node that sets `priority: review`; connect
   **false** to one that sets `priority: standard`.

Run it and inspect the execution. The sample order appears in the `review` branch, and the `standard` node is
skipped. See the [architecture overview](docs/architecture.md) for service boundaries and data flow.
