"""The routes that start agent work (API_CONTRACT.md §7.3, §7.7).

``create_app`` registers this router only for local execution, or when a test
gives it a judge stage. In production it is never registered.
"""

from __future__ import annotations

import asyncio
import json
from typing import Any

from fastapi import APIRouter, Depends, Request
from fastapi.responses import JSONResponse

from app.agents.lineup import VERSIONS
from app.api.access import require_access_code
from app.api.errors import ApiError, internal_error, not_found, validation_error
from app.api.routes import parse_run_id
from app.api.views import timestamp
from app.db.models import CASE_ID
from app.db.session import create_session_factory, get_engine
from app.orchestration.creation import (
    DailyLimitReachedError,
    IdempotencyConflictError,
    RunAlreadyActiveError,
    charge_sheet_issues,
    create_run,
    is_valid_idempotency_key,
    normalise_charge_sheet,
)
from app.orchestration.orchestrator import DispatchError, Orchestrator
from app.orchestration.retry import (
    RetryNotEligibleError,
    RetryTargetNotFoundError,
    accept_retry,
)

# The handlers declare no body parameter: see require_access_code.
run_actions_router = APIRouter(prefix="/api", dependencies=[Depends(require_access_code)])


def _parse_json(body: bytes) -> Any:
    try:
        return json.loads(body)
    except (ValueError, RecursionError):
        raise validation_error([{"field": "body", "issue": "Must be valid JSON."}]) from None


def _already_active(exc: RunAlreadyActiveError) -> ApiError:
    return ApiError(
        409, "RUN_ALREADY_ACTIVE", "Another run is in progress. Wait until it has finished.",
        [{"run_id": str(exc.run_id), "run_status": exc.run_status}],
    )


@run_actions_router.post("/cases/{case_id}/run")
async def start_run(case_id: str, request: Request) -> JSONResponse:
    if case_id != CASE_ID:
        raise not_found()
    media_type = request.headers.get("Content-Type", "").partition(";")[0].strip().lower()
    if media_type != "application/json":
        raise validation_error([{"field": "Content-Type", "issue": "Must be application/json."}])
    payload = _parse_json(await request.body())
    issues = charge_sheet_issues(payload)
    key = request.headers.get("Idempotency-Key")
    if key is not None and not is_valid_idempotency_key(key):
        issues.append(
            {"field": "Idempotency-Key", "issue": "Must be 1 to 255 printable ASCII characters."}
        )
    version = request.query_params.get("version", "1")
    if version not in map(str, VERSIONS):
        issues.append({"field": "version", "issue": "Must be 1 or 2."})
    if issues:
        raise validation_error(issues)

    orchestrator: Orchestrator = request.app.state.orchestrator
    await orchestrator.check_allowed()
    try:
        run = await asyncio.to_thread(
            create_run,
            create_session_factory(get_engine(request.app)),
            normalise_charge_sheet(payload),
            idempotency_key=key,
            daily_limit=request.app.state.settings.tribunal_daily_run_limit,
            version=int(version),
        )
    except IdempotencyConflictError:
        raise ApiError(
            409, "IDEMPOTENCY_CONFLICT",
            "This idempotency key was already used with a different request.",
        ) from None
    except RunAlreadyActiveError as exc:
        raise _already_active(exc) from None
    except DailyLimitReachedError as exc:
        raise ApiError(
            429, "RATE_LIMITED", "The daily run limit has been reached.",
            [{"limit": exc.limit, "reset_at": timestamp(exc.reset_at)}],
        ) from None

    if run.created:
        try:
            await orchestrator.dispatch_run(run.run_id)
        except DispatchError as exc:
            raise internal_error(
                [{"run_id": str(run.run_id), "run_status": exc.run_status or run.run_status}]
            ) from None
    return JSONResponse(
        {
            "run_id": str(run.run_id),
            "case_id": run.case_id,
            "tribunal_version": int(version),
            "run_status": run.run_status,
            "created_at": timestamp(run.created_at),
            "poll_url": f"/api/runs/{run.run_id}",
        },
        status_code=202 if run.created else 200,
    )


@run_actions_router.post("/runs/{run_id}/retry/{agent_id}")
async def retry_agent(run_id: str, agent_id: str, request: Request) -> JSONResponse:
    body = await request.body()
    if body.strip() and _parse_json(body) != {}:
        raise validation_error([{"field": "body", "issue": "Must be empty or {}."}])
    orchestrator: Orchestrator = request.app.state.orchestrator
    await orchestrator.check_allowed()
    try:
        accepted = await asyncio.to_thread(
            accept_retry,
            create_session_factory(get_engine(request.app)),
            parse_run_id(run_id),
            agent_id,
            judge_stage=orchestrator.judge_stage,
            model_id=orchestrator.model_id,
            version_2_models=orchestrator.version_2_models,
        )
    except RetryTargetNotFoundError:
        raise not_found() from None
    except RetryNotEligibleError as exc:
        raise ApiError(
            409, "RETRY_NOT_ELIGIBLE", "This agent cannot be retried now.",
            [{"reason": exc.reason}],
        ) from None
    except RunAlreadyActiveError as exc:
        raise _already_active(exc) from None

    execution = {
        "execution_id": str(accepted.execution_id),
        "attempt_number": accepted.attempt_number,
    }
    try:
        await orchestrator.dispatch_attempt(accepted.execution_id, agent_id)
    except DispatchError as exc:
        # run_status is None only if the failure could not be recorded, in which
        # case the committed state is still the accepted one.
        recorded = exc.run_status is not None
        raise internal_error(
            [
                {
                    "run_id": str(accepted.run_id),
                    "run_status": exc.run_status if recorded else accepted.run_status,
                    **execution,
                    "execution_status": "FAILED" if recorded else accepted.execution_status,
                }
            ]
        ) from None
    return JSONResponse(
        {
            "run_id": str(accepted.run_id),
            "run_status": accepted.run_status,
            "retried_agent_id": accepted.agent_id,
            "kind": accepted.kind,
            "execution": {**execution, "execution_status": accepted.execution_status},
        },
        status_code=202,
    )
