Create a root-level CLAUDE.md for The Tribunal project.

Repository: D:\DOWNLOADS\agentic_proj

Read the existing project documentation before creating it:
- context/CONTEXT.md
- specification/PROJECT_SPEC.md
- specification/AGENT_PROTOCOL.md
- specification/UI_SPEC.md
- specification/ARCHITECTURE.md
- specification/DECISIONS.md
- specification/API_CONTRACT.md

The CLAUDE.md must provide persistent project instructions covering:

1. Project purpose and the TRB-JS-001 case.
2. The four advocate identities and three independent judges.
3. Strict evidence boundaries and permitted verdicts.
4. Judge isolation and prohibition on verdict aggregation.
5. Approved technology stack: React, TypeScript, FastAPI, Python 3.12, OpenRouter, Qwen4 35B A3B, PostgreSQL, SQLAlchemy, Psycopg, Alembic and Render.
6. Run statuses, agent statuses, retries, failure handling and audit requirements.
7. Security requirements: never commit credentials, never expose API keys, and never modify .env.
8. Development rules: inspect existing code before editing, follow the specifications, use small implementation tasks and run tests.
9. Git discipline: inspect git status before work, maintain meaningful commits, explain what changed and why, and never rewrite history to misrepresent development dates.
10. Project workflow: plan, implementation, verification and human review before moving to the next major task.

Current verified project progress:
- Milestone 1 documentation committed and pushed as 4d6b96e.
- Milestone 2 Task 1, FastAPI backend foundation, committed and pushed as bf2d18c.
- Backend foundation tests: 37 passed.
- PostgreSQL database implementation is the next task.
- The application has not yet been deployed.

Important:
- Do not duplicate all seven specification documents in CLAUDE.md.
- Refer to them as the authoritative detailed requirements.
- Keep CLAUDE.md concise, useful and accurate.
- Do not invent completed work or deployment details.
- Do not modify any other file.
- Do not commit or push.

Create CLAUDE.md in the repository root and report completion.