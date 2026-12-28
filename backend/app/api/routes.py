"""Read-only API routes (API_CONTRACT.md §7.1, §7.2, §7.4 to §7.6)."""

from __future__ import annotations

import uuid
from typing import Annotated, Any

from fastapi import APIRouter, Depends, Query, Request
from sqlalchemy.orm import Session

from app.api.access import require_access_code
from app.api.errors import not_found
from app.api.views import audit_view, case_view, run_list_view, run_view
from app.db.models import CASE_ID
from app.db.session import DatabaseNotConfiguredError, check_database, get_engine, get_session

router = APIRouter(prefix="/api")
protected_router = APIRouter(prefix="/api", dependencies=[Depends(require_access_code)])

DbSession = Annotated[Session, Depends(get_session)]
Offset = Annotated[int, Query(ge=0, le=2_147_483_647)]


@router.get("/health")
def health(request: Request) -> dict[str, str | bool]:
    """Liveness check (API_CONTRACT.md §7.1).

    The service is up whenever this returns. ``database`` is "ok" only if a
    connection was actually made; it is "unavailable" when DATABASE_URL is not
    configured or the database cannot be reached. No secrets, settings or
    paths are included. ``local_execution`` is present, and true, only while
    this process serves the routes that start agents: never in production.
    """
    try:
        engine = get_engine(request.app)
    except DatabaseNotConfiguredError:
        engine = None
    body: dict[str, str | bool] = {
        "status": "ok", "database": "ok" if check_database(engine) else "unavailable"
    }
    if request.app.state.local_execution:
        body["local_execution"] = True
    return body


@router.get("/cases/{case_id}")
def get_case(case_id: str, request: Request) -> dict[str, Any]:
    if case_id != CASE_ID:
        raise not_found()
    settings = request.app.state.settings
    return case_view(settings.tribunal_model_id, settings.tribunal_version_2_models)


def parse_run_id(run_id: str) -> uuid.UUID:
    """A malformed id names no run, so it is 404 like any other unknown id."""
    try:
        return uuid.UUID(run_id)
    except ValueError:
        raise not_found() from None


@protected_router.get("/runs")
def list_runs(
    session: DbSession,
    limit: Annotated[int, Query(ge=1, le=100)] = 20,
    offset: Offset = 0,
    version: Annotated[int | None, Query(ge=1, le=2)] = None,
) -> dict[str, Any]:
    return run_list_view(session, limit, offset, version)


@protected_router.get("/runs/{run_id}")
def get_run(run_id: str, session: DbSession) -> dict[str, Any]:
    view = run_view(session, parse_run_id(run_id))
    if view is None:
        raise not_found()
    return view


@protected_router.get("/runs/{run_id}/audit")
def get_audit(
    run_id: str,
    session: DbSession,
    limit: Annotated[int, Query(ge=1, le=500)] = 100,
    offset: Offset = 0,
) -> dict[str, Any]:
    view = audit_view(session, parse_run_id(run_id), limit, offset)
    if view is None:
        raise not_found()
    return view
