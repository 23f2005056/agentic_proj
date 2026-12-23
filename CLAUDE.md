# The Tribunal - project instructions

The detailed, authoritative requirements are in `context/CONTEXT.md` and `specification/` (PROJECT_SPEC, AGENT_PROTOCOL, UI_SPEC, ARCHITECTURE, DECISIONS, API_CONTRACT). Read the relevant document before changing behaviour. If code and a specification disagree, stop and ask; do not silently change either. Never modify the specifications unless explicitly asked.

## 1. Purpose and case
A web app in which four advocate LLM agents argue case TRB-JS-001 (the judgment of Jon Snow) and three independent judge agents each issue a separate verdict. The canonical decision under review: "Jon Snow intentionally stabbed Daenerys in the throne room after the fall of King's Landing." The human keeps final judgment.

## 2. Agents
- Advocates: ADV-01 Jon Snow, ADV-02 Tyrion Lannister, ADV-03 Daenerys Targaryen, ADV-04 Grey Worm.
- Judges: JUD-01 (Kant-inspired: Duty and Right), JUD-02 (Mill-inspired: Harm and Liberty), JUD-03 (Arendt-inspired: Power and Responsibility).

## 3. Evidence and verdicts
- Evidence boundary: the HBO series through Season 8, Episode 6. No books, outside lore or real-world sources.
- Permitted verdicts are exactly `JUSTIFIED` or `NOT JUSTIFIED`.

## 4. Judge isolation
- Judges are independent and never see each other's reasoning or verdicts.
- There is never a combined, majority or aggregated verdict, in code, API or UI.

## 5. Approved stack
React, Vite, TypeScript (frontend, not started); FastAPI, Python 3.12 (backend); OpenRouter with model `qwen/qwen4-35b-a3b` (Qwen4 35B A3B); PostgreSQL (Supabase) with synchronous SQLAlchemy 2.x, Psycopg 3 and Alembic; Render hosting. Do not add or swap major technologies without approval.

## 6. Runs, retries, failures, audit
- Run statuses: CREATED, ADVOCATES_RUNNING, JUDGES_RUNNING, COMPLETED, INCOMPLETE, FAILED, INTERRUPTED.
- Agent statuses: PENDING, RUNNING, COMPLETED, FAILED, TIMED_OUT, INVALID_OUTPUT.
- At most two attempts per agent per run; every attempt gets its own `agent_executions` row. The provider adapter never retries; the orchestration layer owns retries.
- Execution error codes: PROVIDER_ERROR, INTERNAL_ERROR, PROCESS_INTERRUPTED, TIMEOUT, OUTPUT_PARSE_ERROR, SCHEMA_VALIDATION_FAILED.
- Timeout is `TRIBUNAL_AGENT_TIMEOUT_SECONDS` (default 120), giving TIMED_OUT / TIMEOUT.
- Startup reconciliation marks abandoned attempts FAILED (PROCESS_INTERRUPTED) and unfinished runs INTERRUPTED. INCOMPLETE is a settled state.
- Audit records must preserve what was run and its outcome (see API_CONTRACT).

## 7. Security
- Never commit credentials, API keys, the access code or `DATABASE_URL`.
- Never expose them in code, logs, exceptions, API responses or tests.
- Never create or modify the real `.env`; only `.env.example` with placeholders.
- Never log raw prompts or generated content.
- No live OpenRouter calls and no Supabase/cloud connections unless the human separately authorises them.

## 8. Development rules
- Inspect existing code before editing; follow the specifications.
- Work in small tasks with tests; run the full suite (`.venv/Scripts/python -m pytest`) before reporting. On this Windows machine use the `.venv` Python, not bare `python`.
- Do not add dependencies unnecessarily. Tests must need no network or credentials.
- Do not claim something is verified (PostgreSQL, live OpenRouter, deployment) unless it was.

## 9. Git discipline
- Run `git status` before starting work.
- Keep commits meaningful and explain what changed and why.
- Never rewrite history to misrepresent development dates.
- Do not commit or push unless asked.

## 10. Workflow
Plan, implement, verify, then stop for human review before the next major task.

## Current verified project progress
- Milestone 1 documentation committed and pushed as 4d6b96e.
- Milestone 2 Task 1, FastAPI backend foundation, committed as bf2d18c.
- Milestone 2 Task 2, PostgreSQL database foundation (SQLAlchemy models, Alembic migration), committed as c053e69.
- Asynchronous OpenRouter provider adapter (backend/app/providers/, tests/test_openrouter_provider.py) is implemented but currently UNCOMMITTED. It uses httpx.AsyncClient with one total asyncio.timeout deadline, strict JSON Schema requests, no retries and no model fallback.
- Full automated test suite: 173 passed (reported).
- Not yet verified: no live OpenRouter request has been made, and the database has not been run against a real PostgreSQL server.
- Not yet implemented: advocate and judge agents, orchestration, run endpoints, React frontend.
- Next task: controlled live OpenRouter verification (needs separate human authorisation), followed by advocate-agent implementation.
- The application has not been deployed.
