"""The shared access code (API_CONTRACT.md §3, ADR-010)."""

from __future__ import annotations

import hmac
import logging

from fastapi import Request

from app.api.attempt_limit import MAX_FAILURES, client_key
from app.api.errors import ApiError, not_found

logger = logging.getLogger(__name__)

_LOOPBACK = ("127.0.0.1", "::1")


async def require_access_code(request: Request) -> None:
    """Router dependency for protected routes.

    FastAPI parses a *declared* JSON body before it runs dependencies. Protected
    routes therefore declare no body and read it themselves, after this check.
    With no code configured, every protected request is refused.

    A client with too many wrong codes gets 429, even for the right code: otherwise
    it could go on guessing. A request without a code is not a guess, so not counted.
    """
    settings = request.app.state.settings
    limiter = request.app.state.attempt_limiter
    client = client_key(request, behind_render=settings.render)
    wait = limiter.retry_after(client)
    if wait is not None:
        raise ApiError(
            429, "RATE_LIMITED", "Too many incorrect access codes. Try again later.",
            [{"retry_after_seconds": wait}], headers={"Retry-After": str(wait)},
        )
    expected = settings.tribunal_access_code
    supplied = request.headers.get("X-Tribunal-Access-Code", "")
    # Header bytes are decoded as Latin-1; undo that to compare the raw bytes.
    if expected is None or not hmac.compare_digest(
        supplied.encode("latin-1"), expected.get_secret_value().encode("utf-8")
    ):
        if expected is not None and supplied:
            limiter.record_failure(client)
            if limiter.retry_after(client) is not None:
                # Neither the address nor the code is logged.
                logger.warning("A client reached %d incorrect access codes.", MAX_FAILURES)
        raise ApiError(401, "UNAUTHORIZED", "A valid access code is required.")


async def require_local_caller(request: Request) -> None:
    """Answer other computers as if the route did not exist (local execution only)."""
    if request.client is None or request.client.host not in _LOOPBACK:
        raise not_found()
