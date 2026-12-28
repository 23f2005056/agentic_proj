"""Background execution of runs (API_CONTRACT.md §7.3, §7.7, ADR-012).

One Orchestrator exists per process and owns the only semaphore, so its limit
covers every advocate and judge execution. Work does not survive a restart:
startup reconciliation settles whatever was unfinished.

Nothing here repeats a provider call. Only database writes that record a
failure are repeated.
"""

from __future__ import annotations

import asyncio
import logging
import uuid
from collections.abc import Callable, Coroutine, Iterable, Mapping
from typing import Any, TypeVar

from sqlalchemy.orm import Session, sessionmaker

from app.agents.attempts import (
    AttemptResult,
    create_first_attempt,
    fail_undispatched_attempt,
    finish_attempt,
)
from app.agents.executor import CompletionClient, execute_advocate_attempt
from app.agents.lineup import DEFAULT_VERSION_2_MODELS, model_for
from app.agents.registry import ADVOCATE_IDS, JUDGE_IDS
from app.db.models import AgentExecution, CaseRun
from app.orchestration.judge_stage import JudgeStage
from app.orchestration.lifecycle import RunStateError, change_status, lock_run, settle

logger = logging.getLogger(__name__)
T = TypeVar("T")

MAX_CONCURRENT_EXECUTIONS = 4
# Waits between attempts to record a failure in the database.
RECORD_BACKOFF_SECONDS = (0.5, 1.0, 2.0, 4.0)


class DispatchError(Exception):
    """Work could not be scheduled. ``run_status`` is the committed status, or
    None if the failure could not be recorded either."""

    def __init__(self, run_status: str | None) -> None:
        super().__init__("Background execution could not be scheduled.")
        self.run_status = run_status


class Orchestrator:
    def __init__(
        self,
        session_factory: sessionmaker[Session],
        client: CompletionClient,
        *,
        judge_stage: JudgeStage,
        model_id: str,
        version_2_models: Mapping[str, str] = DEFAULT_VERSION_2_MODELS,
        max_concurrent: int | None = None,
        guard: Callable[[], None] | None = None,
    ) -> None:
        """``model_id`` plays every agent of a Version 1 run; ``version_2_models`` names
        one model for each agent of a Version 2 run. ``max_concurrent`` overrides the limit. With 1, agents run in dispatch
        order (the semaphore is first come, first served), which is registry order.
        ``guard`` runs before every provider call and raises if this process may not
        make one; the attempt then fails without a call."""
        limit = MAX_CONCURRENT_EXECUTIONS if max_concurrent is None else max_concurrent
        if limit < 1:  # nothing would ever start
            raise ValueError("max_concurrent must be at least 1.")
        self._session_factory = session_factory
        self._client = client
        self.judge_stage = judge_stage
        self.model_id = model_id
        self.version_2_models = version_2_models
        self._semaphore = asyncio.Semaphore(limit)
        self._guard = guard
        # Strong references: asyncio itself keeps only weak ones.
        self._tasks: set[asyncio.Task[None]] = set()

    async def check_allowed(self) -> None:
        """Raise if this process may not start agent work."""
        if self._guard is not None:
            await asyncio.to_thread(self._guard)

    # ---- entry points: call after the creating transaction has committed ----

    async def dispatch_run(self, run_id: uuid.UUID) -> None:
        """Start a CREATED run in the background."""
        try:
            self._spawn(self._start_run(run_id))
        except Exception as exc:
            logger.error("Run %s could not be scheduled: %s", run_id, type(exc).__name__)
            raise DispatchError(
                await self._record(self._fail_run, run_id, "DISPATCH_FAILED")
            ) from None

    async def dispatch_attempt(self, execution_id: uuid.UUID, agent_id: str) -> None:
        """Start one PENDING attempt in the background."""
        try:
            self._spawn(self._execute(execution_id, agent_id))
        except Exception as exc:
            logger.error("Attempt %s could not be scheduled: %s", execution_id, type(exc).__name__)
            await self._record(self._fail_attempt, execution_id)
            raise DispatchError(
                await self._record(self._run_status_of, execution_id)
            ) from None

    async def wait_idle(self) -> None:
        """Wait until no background work is left."""
        while self._tasks:
            await asyncio.wait(set(self._tasks))

    async def shutdown(self) -> None:
        """Cancel background work. Unfinished attempts are left for reconciliation."""
        while self._tasks:
            tasks = set(self._tasks)
            for task in tasks:
                task.cancel()
            await asyncio.gather(*tasks, return_exceptions=True)

    # ---- background tasks ----

    def _spawn(self, coroutine: Coroutine[Any, Any, None]) -> None:
        try:
            task = asyncio.create_task(coroutine)
        except BaseException:
            coroutine.close()
            raise
        self._tasks.add(task)
        task.add_done_callback(self._tasks.discard)

    async def _start_run(self, run_id: uuid.UUID) -> None:
        try:
            attempts = await asyncio.to_thread(self._create_advocate_attempts, run_id)
        except Exception as exc:
            # The transaction rolled back, so the run is still CREATED.
            logger.error("Run %s could not be set up: %s", run_id, type(exc).__name__)
            await self._record(self._fail_run, run_id, "SETUP_FAILED")
            return
        await self._dispatch_all(attempts)

    async def _dispatch_all(self, attempts: Iterable[tuple[uuid.UUID, str]]) -> None:
        """Dispatch each attempt; one that cannot start does not stop the others."""
        failures = []
        for execution_id, agent_id in attempts:
            try:
                self._spawn(self._execute(execution_id, agent_id))
            except Exception as exc:
                logger.error(
                    "Attempt %s could not be scheduled: %s", execution_id, type(exc).__name__
                )
                failures.append(execution_id)
        for execution_id in failures:
            await self._record(self._fail_attempt, execution_id)

    async def _execute(self, execution_id: uuid.UUID, agent_id: str) -> None:
        judges: list[tuple[uuid.UUID, str]] = []

        def on_terminal(session: Session, execution: AgentExecution) -> None:
            # May run a second time if the first transaction rolled back.
            judges.clear()
            judges.extend(zip(self._settle(session, execution.run_id), JUDGE_IDS))

        execute = (
            self.judge_stage.execute if agent_id in JUDGE_IDS else execute_advocate_attempt
        )
        try:
            # The attempt is still PENDING here and holds no session. The provider
            # timeout starts only once the call itself does.
            async with self._semaphore:
                await self.check_allowed()
                await execute(
                    self._session_factory, self._client, execution_id, on_terminal=on_terminal
                )
        except Exception as exc:
            logger.error("Attempt %s ended unexpectedly: %s", execution_id, type(exc).__name__)
            if await self._record(self._fail_attempt, execution_id) is not False:
                return
            # Already terminal: the commit succeeded although it was reported as an
            # error, so any judges it created exist and still need dispatching.
        await self._dispatch_all(judges)

    # ---- database units, each with its own session ----

    async def _record(self, unit: Callable[..., T], *args: Any) -> T | None:
        """Run a failure-recording unit, repeating it with back-off (§7.7).

        Returns None when every attempt failed; reconciliation then applies.
        """
        for delay in (*RECORD_BACKOFF_SECONDS, None):
            try:
                return await asyncio.to_thread(unit, *args)
            except Exception as exc:
                logger.error("%s failed: %s", unit.__name__, type(exc).__name__)
            if delay is not None:
                await asyncio.sleep(delay)
        return None

    def _settle(self, session: Session, run_id: uuid.UUID) -> tuple[uuid.UUID, ...]:
        return settle(
            session, run_id, judge_stage=self.judge_stage,
            model_id=self.model_id, version_2_models=self.version_2_models,
        )

    def _model(self, run: CaseRun, agent_id: str) -> str:
        return model_for(
            run.tribunal_version, agent_id,
            model_id=self.model_id, version_2_models=self.version_2_models,
        )

    def _create_advocate_attempts(self, run_id: uuid.UUID) -> list[tuple[uuid.UUID, str]]:
        with self._session_factory() as session, session.begin():
            run = lock_run(session, run_id)
            if run is None or run.run_status != "CREATED":
                raise RunStateError("The run is not CREATED.")
            attempts = [
                (create_first_attempt(session, run_id, a, model_id=self._model(run, a)).id, a)
                for a in ADVOCATE_IDS
            ]
            change_status(session, run, "ADVOCATES_RUNNING")
            return attempts

    def _fail_run(self, run_id: uuid.UUID, reason: str) -> str:
        """CREATED -> FAILED. Returns the committed run status."""
        with self._session_factory() as session, session.begin():
            run = lock_run(session, run_id)
            if run is None:
                raise RunStateError("The run does not exist.")
            if run.run_status == "CREATED":
                change_status(session, run, "FAILED", reason=reason)
            return run.run_status

    def _fail_attempt(self, execution_id: uuid.UUID) -> bool:
        """Fail an attempt this process no longer executes, then settle the run.

        Returns False, changing nothing, if the attempt is already terminal.
        """
        with self._session_factory() as session, session.begin():
            execution = session.get_one(AgentExecution, execution_id)
            lock_run(session, execution.run_id)
            session.refresh(execution)
            if execution.execution_status == "PENDING":
                fail_undispatched_attempt(session, execution_id)
            elif execution.execution_status == "RUNNING":
                finish_attempt(
                    session, execution_id,
                    AttemptResult(
                        "FAILED", "INTERNAL_ERROR", "An internal error occurred during execution."
                    ),
                )
            else:
                return False
            # A failed attempt never satisfies a stage, so this creates no judges.
            self._settle(session, execution.run_id)
            return True

    def _run_status_of(self, execution_id: uuid.UUID) -> str:
        with self._session_factory() as session:
            return session.get_one(AgentExecution, execution_id).run.run_status
