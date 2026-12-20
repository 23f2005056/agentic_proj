"""API routes. Only the health check exists at the backend-foundation stage."""

from __future__ import annotations

from fastapi import APIRouter

router = APIRouter(prefix="/api")


@router.get("/health")
def health() -> dict[str, str]:
    """Liveness check (API_CONTRACT.md §7.1).

    No database or provider is connected yet, so the database is reported as
    "unavailable" rather than claiming a health that has not been checked.
    No secrets, settings or paths are included.
    """
    return {"status": "ok", "database": "unavailable"}
