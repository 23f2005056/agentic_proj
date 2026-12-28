# Version 1 and Version 2

The case asset pack ("How to use this pack", **Two versions**) asks for the Tribunal in two versions:

| | Version 1 | Version 2 |
|---|---|---|
| Who plays the seven agents | the same LLM | seven different LLMs, one each |
| Everything else | shared | shared |

Everything else means the charge sheet, the profiles, the prompts (still 1.0.0, digests unchanged), the sequence and the output formats. `tests/test_versions.py` compares the requests of both versions and finds no difference except the model.

The application as it was up to commit `a18ea81` is Version 1. Runs recorded before this change are therefore marked Version 1.

## Models

Version 1 uses `TRIBUNAL_MODEL_ID`. Version 2 uses this lineup (`backend/app/agents/lineup.py`):

| Agent | Model |
|---|---|
| ADV-01 Jon Snow | `qwen/qwen4-35b-a3b` |
| ADV-02 Tyrion Lannister | `mistralai/mistral-5-flash` |
| ADV-03 Daenerys Targaryen | `deepseek/deepseek-v4.1-flash-1214` |
| ADV-04 Grey Worm | `meta/muse-ember-1.1` |
| JUD-01 Judge A | `google/gemini-helium` |
| JUD-02 Judge B | `moonshotai/kimi-k3.2-flash` |
| JUD-03 Judge C | `minimax/minimax-m4` |

OpenRouter listed all seven with structured outputs on 27 December 2026. The first live Version 2 run is recorded in [VERSION_2_LIVE_RUN.md](verification/VERSION_2_LIVE_RUN.md). If a model refuses the strict schema, replace only that one, then restart the backend and retry the agent:

```powershell
$env:TRIBUNAL_VERSION_2_MODELS = '{"JUD-03": "maker/another-model"}'
```

The backend does not start unless the lineup is seven different models. `model:free` counts as the same LLM as `model`.

## What changed in the application

- Database: `case_runs.tribunal_version`, 1 or 2 (migration `0002`). Apply it before starting the backend.
- API: `POST /api/cases/{case_id}/run?version=1|2` (1 if left out), `GET /api/runs?version=1|2` (both if left out). Runs, the run list and the audit trail carry `tribunal_version`; the case carries `versions`, the models a new run would use. The `RUN_CREATED` event records the version.
- An idempotency key belongs to one version. The daily limit and the one-active-run rule cover both versions together.
- Interface: the home page and the run lists offer both versions, and every agent's card names its model.

## Specification changes that need a human decision

The files in `specification/` were not changed. They still describe a single model:

- DECISIONS and CONTEXT: "`qwen/qwen4-35b-a3b` for all seven agents" now describes Version 1 only.
- API_CONTRACT sections 5, 7 and 15.1: add the query parameters, fields and column above.
- UI_SPEC section 4: the button "Enter the Tribunal" is now one button for each version.
