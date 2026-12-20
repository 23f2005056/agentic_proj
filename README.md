# The Tribunal

The Tribunal evaluates a historical decision from the HBO series *Game of Thrones* (case TRB-JS-001, the judgment of Jon Snow) through four advocate agents and three independent judge agents, each issuing a separate reasoned verdict. The human user keeps the final judgment.

**Current stage: backend foundation only.** The repository contains the specifications and a minimal FastAPI application with configuration and a health-check endpoint. There is no database, no LLM provider integration, no agents, no run creation and no frontend yet. The Tribunal itself is not functional.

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

Health check: <http://127.0.0.1:8000/api/health> returns `{"status": "ok", "database": "unavailable"}` (no database is connected yet).

## Run the tests

From the repository root:

```powershell
python -m pytest
```

The tests use test-specific settings and need no credentials.
