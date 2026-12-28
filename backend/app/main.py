"""FastAPI application factory."""

from __future__ import annotations

import asyncio
import logging
from contextlib import asynccontextmanager

import httpx
from fastapi import Depends, FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api.access import require_access_code, require_local_caller
from app.api.attempt_limit import AttemptLimiter
from app.api.errors import install_error_handling
from app.api.routes import protected_router, router
from app.api.run_actions import run_actions_router
from app.config import Settings, get_settings
from app.db.execution_lock import ExecutionLock, ExecutionLockHeldError
from app.db.session import (
    DatabaseNotConfiguredError,
    create_session_factory,
    dispose_engine,
    get_engine,
)
from app.orchestration.judge_stage import JudgeStage
from app.orchestration.orchestrator import Orchestrator
from app.orchestration.reconcile import reconcile_interrupted_runs
from app.orchestration.tribunal_judges import TribunalJudgeStage
from app.providers.openrouter import OpenRouterClient

logger = logging.getLogger(__name__)

# OpenRouter reserves credit for each request in flight and can refuse several at once.
LOCAL_MAX_CONCURRENT = 1


class StartupReconciliationError(RuntimeError):
    """The sweep failed, so the application must not serve requests."""


async def _reconcile(app: FastAPI, lock: ExecutionLock, *, executes: bool) -> None:
    """Settle runs interrupted by the previous process (API_CONTRACT.md §11.1).

    Only the holder of the execution lock may do that, because the unfinished runs
    of a live backend are not interrupted (§11.3). A backend that ``executes`` agents
    keeps the lock; any other gives it back, or skips the sweep if it is taken.
    """
    try:
        held = await asyncio.to_thread(lock.acquire)
        if held:
            await asyncio.to_thread(
                reconcile_interrupted_runs, create_session_factory(get_engine(app))
            )
    except Exception as exc:
        logger.error("Startup reconciliation failed: %s", type(exc).__name__)
        # Driver errors can name the host and user, so the cause is not chained.
        raise StartupReconciliationError(
            "Startup reconciliation failed. Check that the database is reachable and migrated."
        ) from None
    if not held:
        if executes:
            logger.error("Another backend that starts agents is using this database.")
            raise ExecutionLockHeldError(
                "Another backend that starts agents is already using this database. "
                "Stop it first. No run was changed."
            )
        logger.warning("Another backend starts agents: startup reconciliation skipped.")
    elif not executes:
        await asyncio.to_thread(lock.release)


def create_app(
    settings: Settings | None = None,
    *,
    judge_stage: JudgeStage | None = None,
    provider_transport: httpx.AsyncBaseTransport | None = None,
) -> FastAPI:
    """Build the application.

    The routes that start agent work are registered only for local execution (see
    ``Settings.local_execution_enabled``), one agent at a time and for callers on
    this computer, or when a test passes ``judge_stage``. In production they are
    never registered. ``provider_transport`` lets tests replace the network.
    """
    settings = settings or get_settings()
    local_execution = settings.local_execution_enabled
    if settings.environment == "production":
        judge_stage = None
    elif local_execution and judge_stage is None:
        judge_stage = TribunalJudgeStage()
    logging.basicConfig(level=settings.log_level)

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        # Never migrates. The engine connects here only when DATABASE_URL is set.
        lock: ExecutionLock | None = None
        try:
            if settings.database_url is None:
                # Nothing to reconcile; the backend still starts for health checks.
                logger.warning("DATABASE_URL is not configured: startup reconciliation skipped.")
            else:
                lock = ExecutionLock(get_engine(app))
                await _reconcile(app, lock, executes=judge_stage is not None)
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
                        version_2_models=settings.tribunal_version_2_models,
                        max_concurrent=LOCAL_MAX_CONCURRENT if local_execution else None,
                        guard=lock.ensure_held if lock is not None else None,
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
            # Last: by now no agent work of this process is left.
            if lock is not None:
                lock.release()
            dispose_engine(app)

    # The generated API documentation is for development only.
    documentation = (
        {"docs_url": None, "redoc_url": None, "openapi_url": None}
        if settings.environment == "production"
        else {}
    )
    app = FastAPI(title="The Tribunal", version="0.1.0", lifespan=lifespan, **documentation)
    app.state.settings = settings
    app.state.attempt_limiter = AttemptLimiter()
    app.state.engine = None
    app.state.local_execution = local_execution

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
    if local_execution:
        # The access code is still checked first, then where the caller is.
        app.include_router(
            run_actions_router,
            dependencies=[Depends(require_access_code), Depends(require_local_caller)],
        )
    elif judge_stage is not None:
        app.include_router(run_actions_router)
    return app


app = create_app()
