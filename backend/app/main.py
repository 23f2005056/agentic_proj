"""FastAPI application factory."""

from __future__ import annotations

import asyncio
import logging
from contextlib import asynccontextmanager

import httpx
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api.errors import install_error_handling
from app.api.routes import protected_router, router
from app.api.run_actions import run_actions_router
from app.config import Settings, get_settings
from app.db.session import (
    DatabaseNotConfiguredError,
    create_session_factory,
    dispose_engine,
    get_engine,
)
from app.orchestration.judge_stage import JudgeStage
from app.orchestration.orchestrator import Orchestrator
from app.orchestration.reconcile import reconcile_interrupted_runs
from app.providers.openrouter import OpenRouterClient

logger = logging.getLogger(__name__)


class StartupReconciliationError(RuntimeError):
    """The sweep failed, so the application must not serve requests."""


async def _reconcile(app: FastAPI) -> None:
    """Settle runs interrupted by the previous process (API_CONTRACT.md §11.1).

    Without DATABASE_URL there is nothing to reconcile, and the backend still
    starts for local health checks.
    """
    if app.state.settings.database_url is None:
        logger.warning("DATABASE_URL is not configured: startup reconciliation skipped.")
        return
    factory = create_session_factory(get_engine(app))
    try:
        await asyncio.to_thread(reconcile_interrupted_runs, factory)
    except Exception as exc:
        logger.error("Startup reconciliation failed: %s", type(exc).__name__)
        # Driver errors can name the host and user, so the cause is not chained.
        raise StartupReconciliationError(
            "Startup reconciliation failed. Check that the database is reachable and migrated."
        ) from None


def create_app(
    settings: Settings | None = None,
    *,
    judge_stage: JudgeStage | None = None,
    provider_transport: httpx.AsyncBaseTransport | None = None,
) -> FastAPI:
    """Build the application.

    The routes that start agent work are registered only when ``judge_stage`` is
    given, because a run cannot be completed without judges. The deployed app
    below passes none. ``provider_transport`` lets tests replace the network.
    """
    settings = settings or get_settings()
    logging.basicConfig(level=settings.log_level)

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        # Never migrates. The engine connects here only when DATABASE_URL is set.
        try:
            await _reconcile(app)
            if judge_stage is None:
                yield
                return
            async with OpenRouterClient.from_settings(
                settings, transport=provider_transport
            ) as client:
                try:
                    app.state.orchestrator = Orchestrator(
                        create_session_factory(get_engine(app)),
                        client,
                        judge_stage=judge_stage,
                        model_id=settings.tribunal_model_id,
                    )
                except DatabaseNotConfiguredError:
                    # Requests that need the database are refused with a safe 500.
                    app.state.orchestrator = None
                try:
                    yield
                finally:
                    if app.state.orchestrator is not None:
                        await app.state.orchestrator.shutdown()
        finally:
            dispose_engine(app)

    app = FastAPI(title="The Tribunal", version="0.1.0", lifespan=lifespan)
    app.state.settings = settings
    app.state.engine = None

    install_error_handling(app)  # inside CORS, so browsers can read error responses
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins,
        allow_credentials=False,
        allow_methods=["GET", "POST", "OPTIONS"],
        allow_headers=["Content-Type", "Idempotency-Key", "X-Tribunal-Access-Code"],
    )
    app.include_router(router)
    app.include_router(protected_router)
    if judge_stage is not None:
        app.include_router(run_actions_router)
    return app


app = create_app()
