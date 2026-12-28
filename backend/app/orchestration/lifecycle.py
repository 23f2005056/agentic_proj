"""Run-level state: transitions, settlement and retry eligibility
(API_CONTRACT.md §8, §10).

Every function works on a caller-supplied session and never commits. Functions
that change a run require the caller to hold its row lock.
"""

from __future__ import annotations

import copy
import logging
import uuid
from collections.abc import Mapping
from datetime import datetime, timezone
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.agents.lineup import DEFAULT_VERSION_2_MODELS, model_for
from app.agents.registry import ADVOCATE_IDS, JUDGE_IDS
from app.db.models import ACTIVE_EXECUTION_STATUSES, AgentExecution, AuditEvent, CaseRun
from app.orchestration.judge_stage import AdvocateArgument, JudgeSetupError, JudgeStage

logger = logging.getLogger(__name__)

# API_CONTRACT.md §8.1. COMPLETED and FAILED are final.
TRANSITIONS: Mapping[str, tuple[str, ...]] = {
    "CREATED": ("ADVOCATES_RUNNING", "FAILED", "INTERRUPTED"),
    "ADVOCATES_RUNNING": ("JUDGES_RUNNING", "INCOMPLETE", "INTERRUPTED"),
    "JUDGES_RUNNING": ("COMPLETED", "INCOMPLETE", "INTERRUPTED"),
    "INCOMPLETE": ("ADVOCATES_RUNNING", "JUDGES_RUNNING"),
    "INTERRUPTED": ("ADVOCATES_RUNNING", "JUDGES_RUNNING"),
    "COMPLETED": (),
    "FAILED": (),
}
UNFINISHED_STATUSES = ("CREATED", "ADVOCATES_RUNNING", "JUDGES_RUNNING")
RESUMABLE_STATUSES = ("INCOMPLETE", "INTERRUPTED")
MAX_ATTEMPTS = 2


class RunStateError(RuntimeError):
    """A run-level transition that API_CONTRACT.md §8.1 does not allow."""


def lock_run(session: Session, run_id: uuid.UUID) -> CaseRun | None:
    return session.scalars(
        select(CaseRun)
        .where(CaseRun.id == run_id)
        .with_for_update()
        .execution_options(populate_existing=True)
    ).one_or_none()


def add_run_event(session: Session, run_id: uuid.UUID, event_type: str, **data: Any) -> None:
    session.add(AuditEvent(run_id=run_id, event_type=event_type, event_data=data))
    session.flush()  # event ids define the chronological order


def change_status(session: Session, run: CaseRun, to: str, *, reason: str | None = None) -> None:
    """Move a locked run to another status and record RUN_STATUS_CHANGED."""
    previous = run.run_status
    if to not in TRANSITIONS[previous]:
        raise RunStateError(f"A run cannot move from {previous} to {to}.")
    run.run_status = to
    if to == "COMPLETED":
        run.completed_at = datetime.now(timezone.utc)
    data = {"from": previous, "to": to}
    if reason is not None:
        data["reason"] = reason
    add_run_event(session, run.id, "RUN_STATUS_CHANGED", **data)


def latest_attempts(session: Session, run_id: uuid.UUID) -> dict[str, AgentExecution]:
    """The latest attempt of each agent that has one."""
    rows = session.scalars(
        select(AgentExecution)
        .where(AgentExecution.run_id == run_id)
        .order_by(AgentExecution.attempt_number)
        .execution_options(populate_existing=True)
    )
    return {row.agent_id: row for row in rows}


def _all_completed(latest: Mapping[str, AgentExecution], agent_ids: tuple[str, ...]) -> bool:
    return all(
        agent_id in latest and latest[agent_id].execution_status == "COMPLETED"
        for agent_id in agent_ids
    )


def create_judge_attempt(
    session: Session,
    run_id: uuid.UUID,
    agent_id: str,
    latest: Mapping[str, AgentExecution],
    *,
    judge_stage: JudgeStage,
    model_id: str,
) -> AgentExecution:
    """Create a judge's attempt 1. Requires four COMPLETED advocate attempts."""
    if not _all_completed(latest, ADVOCATE_IDS):
        raise RunStateError("Judges require four completed advocate arguments.")
    arguments = tuple(
        AdvocateArgument(
            advocate_id,
            latest[advocate_id].id,
            latest[advocate_id].attempt_number,
            copy.deepcopy(latest[advocate_id].validated_output),
        )
        for advocate_id in ADVOCATE_IDS
    )
    try:
        return judge_stage.create_first_attempt(
            session, run_id, agent_id, arguments, model_id=model_id
        )
    except JudgeSetupError as exc:
        # The category only: the message is not guaranteed to be free of content.
        logger.error("%s of run %s could not be set up: %s", agent_id, run_id, exc.category)
        raise


def settle(
    session: Session,
    run_id: uuid.UUID,
    *,
    judge_stage: JudgeStage,
    model_id: str,
    version_2_models: Mapping[str, str] = DEFAULT_VERSION_2_MODELS,
) -> tuple[uuid.UUID, ...]:
    """Apply the settlement rule (§8.2) in the caller's terminal transaction.

    Returns the ids of the judge attempts it created, which the caller must
    dispatch after the transaction commits.
    """
    session.flush()
    run = lock_run(session, run_id)
    if run is None or run.run_status not in ("ADVOCATES_RUNNING", "JUDGES_RUNNING"):
        return ()
    latest = latest_attempts(session, run_id)
    if any(a.execution_status in ACTIVE_EXECUTION_STATUSES for a in latest.values()):
        return ()

    if run.run_status == "JUDGES_RUNNING":
        complete = _all_completed(latest, ADVOCATE_IDS + JUDGE_IDS)
        change_status(session, run, "COMPLETED" if complete else "INCOMPLETE")
        return ()
    if not _all_completed(latest, ADVOCATE_IDS):
        change_status(session, run, "INCOMPLETE")
        return ()
    try:
        # All three or none. The savepoint keeps the caller's terminal write, so a
        # completed advocate stays COMPLETED when the judges cannot be set up.
        with session.begin_nested():
            created = tuple(
                create_judge_attempt(
                    session, run_id, judge_id, latest,
                    judge_stage=judge_stage,
                    model_id=model_for(
                        run.tribunal_version, judge_id,
                        model_id=model_id, version_2_models=version_2_models,
                    ),
                ).id
                for judge_id in JUDGE_IDS
            )
    except JudgeSetupError:
        # Nothing else is expected here. No database error is: the run is locked
        # and has no judge attempt, so a rejected row is a defect and propagates.
        change_status(session, run, "INCOMPLETE", reason="SETUP_FAILED")
        return ()
    change_status(session, run, "JUDGES_RUNNING")
    return created


def retry_refusal(
    run_status: str, agent_id: str, latest: Mapping[str, AgentExecution]
) -> str | None:
    """The first failing check of §10 (checks 2 to 7, in order), or None if eligible.

    The retry endpoint and the derived ``retry_eligible`` field both use this.
    """
    if run_status not in RESUMABLE_STATUSES:
        return "RUN_NOT_RESUMABLE"
    attempt = latest.get(agent_id)
    if attempt is not None:
        if attempt.execution_status in ACTIVE_EXECUTION_STATUSES:
            return "EXECUTION_IN_PROGRESS"
        if attempt.execution_status == "COMPLETED":
            return "NOT_RETRYABLE_STATUS"
        if attempt.attempt_number >= MAX_ATTEMPTS:
            return "ATTEMPT_LIMIT_REACHED"
    if agent_id in JUDGE_IDS:
        if not _all_completed(latest, ADVOCATE_IDS):
            return "ADVOCATES_NOT_COMPLETED"
    elif any(judge_id in latest for judge_id in JUDGE_IDS):
        return "ADVOCATE_LOCKED"
    return None
