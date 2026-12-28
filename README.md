# The Tribunal

The Tribunal evaluates a historical decision from the HBO series *Game of Thrones* (case TRB-JS-001, the judgment of Jon Snow) through four advocate agents and three independent judge agents, each issuing a separate reasoned verdict. The human user keeps the final judgment.

**Live site (read-only):** <https://the-tribunal-trb-js-001.onrender.com>. The results need the shared access code, which is not in this repository. The first load can take about a minute.

**Two versions:** in Version 1 the same LLM plays all seven agents; in Version 2 seven different LLMs do. See [docs/TWO_VERSIONS.md](docs/TWO_VERSIONS.md).

**Current stage: a working application, deployed read-only.** The backend, all four advocates, all three judges and the React frontend are implemented. Starting a run from the frontend is available for local development only. The first real run through it completed on 26 December 2026. Implemented so far:

- A FastAPI backend foundation with configuration and a health-check endpoint.
- A PostgreSQL database layer (SQLAlchemy models and an Alembic migration).
- An asynchronous OpenRouter provider adapter (`backend/app/providers/`) for Qwen4 35B A3B (`qwen/qwen4-35b-a3b`). It sends strict JSON Schema structured-output requests, enforces one total request deadline, and does no retries and no model fallback.
- The advocate-agent layer (`backend/app/agents/`): the four advocate definitions and profiles, prompts (version 1.0.0, frozen by a digest test), structural output validation, and execution of a single attempt with its database record and audit events.
- The judge agents (`backend/app/agents/judge_*.py`, `backend/app/orchestration/tribunal_judges.py`): three profiles, prompts (version 1.0.0, frozen by a separate digest test) and strict verdict validation. Each judge receives its own system message and the same byte-identical user message with all four advocate arguments, and never another judge's output. Judges run through the same execution code as advocates. Verdicts are never combined.
- Run orchestration (`backend/app/orchestration/`): run creation with idempotency, one active run at a time and the daily limit, four-advocate dispatch under a process-wide limit on provider executions (four by default, one in local execution), settlement, user-initiated retries, and startup reconciliation of interrupted runs.
- The read-only API: `GET /api/cases/TRB-JS-001`, `GET /api/runs`, `GET /api/runs/{run_id}` and `GET /api/runs/{run_id}/audit`, with the documented error envelope and access-code check.
- The React frontend (`frontend/`, see its README): recorded runs, arguments, the three separate judgments and the audit trail and, in local execution, starting a run and retrying an agent.

**The routes that start a run or a retry are never registered in production.** They are off by default and can be switched on for local development only: see "Local execution" below.

Tests: the full Python suite reports 1302 passed and none skipped, with warnings treated as errors. 257 of those tests ran against local PostgreSQL 17.12 in a disposable container. The frontend has 46 tests. Provider tests use mocks, and no test needs credentials or internet access.

Live verification: on 25 December 2026 a separate script completed one full run of seven real calls, one at a time. The technical execution was accepted, but **the content quality of the agents' output was not accepted as validated**: see `docs/verification/STAGE_B_LIVE_HUMAN_REVIEW.md`.

On 26 December 2026 the application itself completed its first real run, started locally from the frontend: seven agents, one attempt each, one at a time. The content of that run has not been reviewed. See `docs/verification/LOCAL_LIVE_RUN_VERIFICATION.md`.

Not verified:

- **Supabase or production database connectivity.** PostgreSQL behaviour is known only from the local container.
- **The accuracy of the agents' output.** The content of the real local run has not been reviewed.
- **Real failures and retries in the application.** They have been tested only with a mocked provider.
- **Concurrent live calls.** The only attempt was partly refused by the provider (HTTP 402).
- **Running agents on the live site.** The public site was deployed on 28 December 2026 (Render and Supabase) and is read-only: runs are started locally and then published. See `docs/DEPLOYMENT.md`.

Known limitations:

- **Repeated judge START.** If a stored advocate argument is permanently unusable, every manual START of a judge fails without creating an attempt, so the two-attempt limit never applies and the request can be repeated indefinitely. Nothing changes and the advocates' results are kept, but only a new run helps.
- **Local execution is for this computer only.** The Start and Retry routes answer only loopback addresses (127.0.0.1 and ::1). The feature must never be enabled on a public server, or reached through a proxy or tunnel.
- **Execution lock connection.** The lock that allows one executing backend per database needs a direct or session-mode PostgreSQL connection. It does not work through a transaction-mode pooler.
- **Losing that connection.** A provider request already in flight when the lock's connection is lost cannot be cancelled immediately: it ends with its answer or its timeout. If another backend takes the lock meanwhile, one of its calls can overlap that request. No further call is made without the lock.
- **Wrong access codes.** Ten from one address within 15 minutes lock that address out for up to 15 minutes. The counts are in memory, so a restart clears them, and guessing from many addresses is stopped only by a long, random code.
- **Retry wording.** DECISIONS ADR-001 ("controlled retry behaviour") and AGENT_PROTOCOL §12.5 ("never retries automatically") are worded differently. This is unresolved and needs a human decision; the code currently makes no automatic retries.

Authoritative requirements are in `context/` and `specification/` (start with `specification/API_CONTRACT.md`).

## Prerequisites

- Python 3.12
- Git
- Node.js (frontend)
- Docker (optional: PostgreSQL tests, or a local database)

## Setup (Windows PowerShell)

Python 3.12 must be installed. Run these commands from the repository root:

```powershell
py -3.12 -m venv .venv
Set-ExecutionPolicy -Scope Process -ExecutionPolicy RemoteSigned
.\.venv\Scripts\Activate.ps1
pip install -r backend\requirements-dev.txt
Copy-Item .env.example .env
```

`requirements-dev.txt` adds the test packages to `requirements.txt`, which is all that production installs.

`.env` is a local configuration file and must never be committed (it is excluded by `.gitignore`). It is loaded from the repository root regardless of the directory the server is started from. All values are optional for a local start, but without `TRIBUNAL_ACCESS_CODE` every protected request is refused with 401, and once `DATABASE_URL` is set the database must be reachable and migrated or the backend will not start.

## Run the backend

From the repository root:

```powershell
uvicorn app.main:app --app-dir backend --reload
```

or from `backend\`:

```powershell
uvicorn app.main:app --reload
```

### Local execution

Starting a run and retrying an agent are off by default, and work only for a browser on the same computer. **Every agent call is a real, paid request**: seven for a complete run, one at a time.

Create a local database once. Wait a few seconds between the two commands:

```powershell
docker run -d --name tribunal-local-db -p 127.0.0.1:5433:5432 -e POSTGRES_PASSWORD=local-only -v tribunal-local-data:/var/lib/postgresql/data postgres:17-alpine
.\.venv\Scripts\alembic.exe -c backend\alembic.ini -x "url=postgresql+psycopg://postgres:local-only@127.0.0.1:5433/postgres" upgrade head
```

Start the backend. These settings last for this window only and take priority over `.env`, which still supplies `OPENROUTER_API_KEY`:

```powershell
$env:ENVIRONMENT = "development"
$env:TRIBUNAL_LOCAL_EXECUTION = "true"
$env:DATABASE_URL = "postgresql+psycopg://postgres:local-only@127.0.0.1:5433/postgres"
$env:TRIBUNAL_ACCESS_CODE = "choose-a-code"
.\.venv\Scripts\python.exe -m uvicorn app.main:app --app-dir backend
```

In a second window, run `npm install` once and then `npm run dev` in `frontend\`, and open <https://localhost:5173>. The certificate is made on this computer, so the browser warns once: choose Advanced, then continue. Plain `http://` does not answer.

Choose **Version 1** (one LLM plays all seven agents) or **Version 2** (seven different LLMs) on the home page. See [docs/TWO_VERSIONS.md](docs/TWO_VERSIONS.md).

- Start the backend without `--reload`: a reload interrupts a run in progress.
- Only one run can be active. Starting another, or retrying an agent of an older run, is refused with 409 `RUN_ALREADY_ACTIVE` until it has finished.
- Only one backend can start agents on a database. A second one stops at startup with `ExecutionLockHeldError` and changes nothing. This uses a PostgreSQL session lock, so `DATABASE_URL` must be a direct or session-mode connection, not a transaction-mode pooler.
- With `ENVIRONMENT=production` the routes are never registered, whatever the flag says. Never set the flag on a server.
- Do not share either port with other computers, for example with `npm run dev -- --host` or a tunnel: requests that pass through a proxy on this computer can look local. Do not set `FORWARDED_ALLOW_IPS` to `*`.

**If Windows blocks the PostgreSQL driver** (`DLL load failed while importing pq: An Application Control policy has blocked this file`), run the backend in Docker instead and leave Smart App Control on. Once:

```powershell
docker network create tribunal-local
docker network connect tribunal-local tribunal-local-db
docker compose -f compose.local.yaml build backend
docker compose -f compose.local.yaml run --rm migrate
```

Each time, instead of the `uvicorn` command. It listens on this computer only and reads the same `.env`:

```powershell
$env:TRIBUNAL_ACCESS_CODE = "choose-a-code"
docker compose -f compose.local.yaml up backend
```

Health check: <http://127.0.0.1:8000/api/health> returns `{"status": "ok", "database": "unavailable"}` while `DATABASE_URL` is not set or the database cannot be reached, and `"database": "ok"` only after a real connection succeeds. The health endpoint works without `DATABASE_URL`. It adds `"local_execution": true` only while local execution is on.

## Database

- **Deployment database:** PostgreSQL (intended provider: Supabase), accessed with synchronous SQLAlchemy 2.x and Psycopg 3, with schema managed by Alembic. The design is defined in `specification/API_CONTRACT.md` §15 and has three tables: `case_runs`, `agent_executions` and `audit_events`.
- **Code:** `backend/app/db/models.py` (models and constraints), `backend/app/db/session.py` (lazy engine and session management), `backend/alembic/versions/` (migrations: `0001` the tables, `0002` the version of each run).
- **Startup:** without `DATABASE_URL` the backend starts and makes no connection. With it, startup first marks runs left unfinished by the previous process as `INTERRUPTED`; if that fails, for example because the migrations have not been applied, startup fails. Migrations are never run automatically.
- **`DATABASE_URL` format:** `postgresql+psycopg://USER:PASSWORD@HOST:PORT/DBNAME`. Put the real value only in your local `.env` (never commit it). Database operations fail with a clear, credential-free error when it is missing or not a `postgresql+psycopg://` URL.

### Migrations

Run from the repository root with the virtual environment active. The URL is taken from `DATABASE_URL` (environment or `.env`); `-x url=...` overrides it but may be stored in your shell history.

```powershell
alembic -c backend\alembic.ini upgrade head      # apply all migrations
alembic -c backend\alembic.ini current           # show the applied revision
alembic -c backend\alembic.ini check             # confirm models and migrations agree
alembic -c backend\alembic.ini downgrade base    # remove the tables
alembic -c backend\alembic.ini upgrade head --sql   # print the PostgreSQL SQL without connecting
```

After changing a model, create a new revision with `alembic -c backend\alembic.ini revision --autogenerate -m "describe change"` and review it before applying.

## Run the tests

From the repository root:

```powershell
python -m pytest
```

The tests use test-specific settings and need no credentials.

**SQLite is used only by the automated tests.** The database tests apply the real Alembic migration to temporary, isolated SQLite files. There is no SQLite fallback for the application itself.

**PostgreSQL tests are optional.** They cover what SQLite cannot, such as advisory and row locks under concurrency. They need a running Docker daemon and the image `postgres:17-alpine` (`docker pull postgres:17-alpine`), and are skipped otherwise; the run still succeeds, so check that the summary reports no skipped tests. The test run starts its own container on 127.0.0.1 with in-memory storage and a random password, and removes it afterwards; `DATABASE_URL` is never used.


claude --resume 3e303cdf-802c-4abc-a78a-a8878c48bd4f
