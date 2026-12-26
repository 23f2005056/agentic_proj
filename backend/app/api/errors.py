"""The error envelope (API_CONTRACT.md §6) for every error the API returns."""

from __future__ import annotations

import logging
from typing import Any

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException
from starlette.types import ASGIApp, Message, Receive, Scope, Send

logger = logging.getLogger(__name__)


class ApiError(Exception):
    """An expected error. ``message`` and ``details`` must be safe to return."""

    def __init__(
        self,
        status: int,
        code: str,
        message: str,
        details: list[dict[str, Any]] | None = None,
        *,
        headers: dict[str, str] | None = None,
    ) -> None:
        super().__init__(code)
        self.status, self.code, self.message, self.details = status, code, message, details
        self.headers = headers

    def response(self) -> JSONResponse:
        error: dict[str, Any] = {"code": self.code, "message": self.message}
        if self.details:
            error["details"] = self.details
        return JSONResponse({"error": error}, status_code=self.status, headers=self.headers)


def not_found() -> ApiError:
    return ApiError(404, "NOT_FOUND", "The requested resource was not found.")


def validation_error(details: list[dict[str, str]]) -> ApiError:
    return ApiError(422, "VALIDATION_ERROR", "The request is not valid.", details)


def internal_error(details: list[dict[str, Any]] | None = None) -> ApiError:
    return ApiError(500, "INTERNAL_ERROR", "An unexpected error occurred.", details)


async def _api_error(_request: Request, exc: ApiError) -> JSONResponse:
    return exc.response()


async def _request_validation(_request: Request, exc: RequestValidationError) -> JSONResponse:
    # Only the location and message: the default handler would echo the input.
    return validation_error(
        [{"field": str(e["loc"][-1]), "issue": e["msg"]} for e in exc.errors()]
    ).response()


async def _http_exception(_request: Request, exc: HTTPException) -> JSONResponse:
    # The framework raises these for unknown paths (404) and methods (405). §6
    # defines no code for 405, so an unsupported method is reported as not found.
    return (not_found() if exc.status_code in (404, 405) else internal_error()).response()


class SafeErrorMiddleware:
    """Turn an unexpected exception into a safe 500, logging only its type.

    Installed inside the CORS middleware, so the browser can read the response.
    """

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        started = False

        async def tracked_send(message: Message) -> None:
            nonlocal started
            started = True
            await send(message)

        try:
            await self.app(scope, receive, tracked_send)
        except Exception as exc:
            logger.error("Unhandled error in a request: %s", type(exc).__name__)
            if started:
                raise
            await internal_error().response()(scope, receive, send)


def install_error_handling(app: FastAPI) -> None:
    app.add_exception_handler(ApiError, _api_error)
    app.add_exception_handler(RequestValidationError, _request_validation)
    app.add_exception_handler(HTTPException, _http_exception)
    app.add_middleware(SafeErrorMiddleware)
