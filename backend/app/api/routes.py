"""API routes. Only the health check exists at this stage."""

from __future__ import annotations

from fastapi import APIRouter, Request

from app.db.session import DatabaseNotConfiguredError, check_database, get_engine

router = APIRouter(prefix="/api")


@router.get("/health")
def health(request: Request) -> dict[str, str]:
    """Liveness check (API_CONTRACT.md §7.1).

    The service is up whenever this returns. ``database`` is "ok" only if a
    connection was actually made; it is "unavailable" when DATABASE_URL is not
    configured or the database cannot be reached. No secrets, settings or
    paths are included.
    """
    try:
        engine = get_engine(request.app)
    except DatabaseNotConfiguredError:
        engine = None
    return {"status": "ok", "database": "ok" if check_database(engine) else "unavailable"}
