# The Tribunal

The Tribunal evaluates a historical decision from the HBO series *Game of Thrones* (case TRB-JS-001, the judgment of Jon Snow) through four advocate agents and three independent judge agents, each issuing a separate reasoned verdict. The human user keeps the final judgment.

**Current stage: backend foundation, advocate-agent layer and run orchestration, without judges.** The latest committed checkpoint is a9fb3fc; the orchestration milestone is implemented locally, uncommitted and under human review. Implemented so far:

- A FastAPI backend foundation with configuration and a health-check endpoint.
- A PostgreSQL database layer (SQLAlchemy models and an Alembic migration).
- An asynchronous OpenRouter provider adapter (`backend/app/providers/`) for Qwen4 35B A3B (`qwen/qwen4-35b-a3b`). It sends strict JSON Schema structured-output requests, enforces one total request deadline, and does no retries and no model fallback.
- The advocate-agent layer (`backend/app/agents/`): the four advocate definitions and profiles, prompts (version 1.0.0, frozen by a digest test), structural output validation, and execution of a single attempt with its database record and audit events.
- Run orchestration (`backend/app/orchestration/`): run creation with idempotency and the daily limit, four-advocate dispatch under a process-wide limit of four provider executions, settlement, user-initiated retries, and startup reconciliation of interrupted runs. Judges are reached through a `JudgeStage` interface that has only a test fake.
- The read-only API: `GET /api/cases/TRB-JS-001`, `GET /api/runs`, `GET /api/runs/{run_id}` and `GET /api/runs/{run_id}/audit`, with the documented error envelope and access-code check.

**The routes that start a run or a retry are intentionally not registered in the deployed app.** They are written and tested, but `create_app` registers them only when it is given a judge stage, because a run cannot finish without judges.

Tests: the full suite reports 651 passed and none skipped, with warnings treated as errors. 107 of those tests ran against local PostgreSQL 17.12 in a disposable container. Provider tests use mocks, and no test needs credentials or internet access.

Not verified:

- **Supabase or production database connectivity.** PostgreSQL behaviour is known only from the local container.
- **Live OpenRouter requests.** It is not known whether the provider accepts the strict output schema.
- **Deployment.** The application has not been deployed.

Not implemented: judge prompts, schemas, validation and execution (only the judges' names and frameworks exist), and the React frontend. The complete Tribunal application is not yet functional.

Authoritative requirements are in `context/` and `specification/` (start with `specification/API_CONTRACT.md`).

## Prerequisites

- Python 3.12
- Git

## Setup (Windows PowerShell)

Python 3.12 must be installed. Run these commands from the repository root:

```powershell
py -3.12 -m venv .venv
Set-ExecutionPolicy -Scope Process -ExecutionPolicy RemoteSigned
.\.venv\Scripts\Activate.ps1
pip install -r backend\requirements.txt
Copy-Item .env.example .env
```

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

Health check: <http://127.0.0.1:8000/api/health> returns `{"status": "ok", "database": "unavailable"}` while `DATABASE_URL` is not set or the database cannot be reached, and `"database": "ok"` only after a real connection succeeds. The health endpoint works without `DATABASE_URL`.

## Database

- **Deployment database:** PostgreSQL (intended provider: Supabase), accessed with synchronous SQLAlchemy 2.x and Psycopg 3, with schema managed by Alembic. The design is defined in `specification/API_CONTRACT.md` §15 and has three tables: `case_runs`, `agent_executions` and `audit_events`.
- **Code:** `backend/app/db/models.py` (models and constraints), `backend/app/db/session.py` (lazy engine and session management), `backend/alembic/versions/0001_initial.py` (initial migration).
- **Startup:** without `DATABASE_URL` the backend starts and makes no connection. With it, startup first marks runs left unfinished by the previous process as `INTERRUPTED`; if that fails, for example because the migrations have not been applied, startup fails. Migrations are never run automatically. Run a single backend instance only.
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

**PostgreSQL tests are optional.** They cover what SQLite cannot, such as advisory and row locks under concurrency. They need a running Docker daemon and the image `postgres:17-alpine` (`docker pull postgres:17-alpine`), and are skipped otherwise. The test run starts its own container on 127.0.0.1 with in-memory storage and a random password, and removes it afterwards; `DATABASE_URL` is never used.


claude --resume 3e303cdf-802c-4abc-a78a-a8878c48bd4f
