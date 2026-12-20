# The Tribunal

The Tribunal evaluates a historical decision from the HBO series *Game of Thrones* (case TRB-JS-001, the judgment of Jon Snow) through four advocate agents and three independent judge agents, each issuing a separate reasoned verdict. The human user keeps the final judgment.

**Current stage: backend and database foundation only.** The repository contains the specifications, a minimal FastAPI application with configuration and a health-check endpoint, and the database layer (SQLAlchemy models and an Alembic migration). There is no LLM provider integration, no agents, no run creation and no frontend yet, and the database has not been verified against a real PostgreSQL server. The Tribunal itself is not functional.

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

`.env` is a local configuration file and must never be committed (it is excluded by `.gitignore`). It is loaded from the repository root regardless of the directory the server is started from. Fill in the required environment values (OpenRouter key, database URL, access code) when the corresponding features are implemented; they are optional at this stage.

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
- **No connection at import or startup:** engines are created lazily, and migrations are never run automatically when the API starts.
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

**SQLite is used only by the automated tests.** The database tests create temporary, isolated SQLite files, apply the real Alembic migration to them and check the constraints, including the partial unique index. The PostgreSQL behaviour (JSONB, UUID, BIGSERIAL, partial indexes) is checked only by rendering the DDL and the offline migration SQL; **the migration has not been run against a real PostgreSQL server yet.** There is no SQLite fallback for the application itself.
