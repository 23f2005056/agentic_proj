"""The shared access code (API_CONTRACT.md §3, ADR-010)."""

from __future__ import annotations

import hmac

from fastapi import Request

from app.api.errors import ApiError


async def require_access_code(request: Request) -> None:
    """Router dependency for protected routes.

    FastAPI parses a *declared* JSON body before it runs dependencies. Protected
    routes therefore declare no body and read it themselves, after this check.
    With no code configured, every protected request is refused.
    """
    expected = request.app.state.settings.tribunal_access_code
    supplied = request.headers.get("X-Tribunal-Access-Code", "")
    # Header bytes are decoded as Latin-1; undo that to compare the raw bytes.
    if expected is None or not hmac.compare_digest(
        supplied.encode("latin-1"), expected.get_secret_value().encode("utf-8")
    ):
        raise ApiError(401, "UNAUTHORIZED", "A valid access code is required.")
