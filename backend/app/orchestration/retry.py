"""User-initiated retry or start of one agent (API_CONTRACT.md §7.7, §10)."""

from __future__ import annotations

import uuid
from collections.abc import Mapping
from dataclasses import dataclass

from sqlalchemy.orm import Session, sessionmaker

from app.agents.attempts import add_execution_event, create_first_attempt, create_retry_attempt
from app.agents.lineup import DEFAULT_VERSION_2_MODELS, model_for
from app.agents.registry import AGENT_ROLE, JUDGE_IDS
from app.orchestration.creation import lock_run_starts, refuse_if_a_run_is_active
from app.orchestration.judge_stage import JudgeStage
from app.orchestration.lifecycle import (
    add_run_event,
    change_status,
    create_judge_attempt,
    latest_attempts,
    lock_run,
    retry_refusal,
)


class RetryTargetNotFoundError(Exception):
    """The run does not exist, or the agent id is not in the registry."""


class RetryNotEligibleError(Exception):
    def __init__(self, reason: str) -> None:
        super().__init__(reason)
        self.reason = reason


@dataclass(frozen=True)
class AcceptedRetry:
    run_id: uuid.UUID
    run_status: str
    agent_id: str
    kind: str
    execution_id: uuid.UUID
    attempt_number: int
    execution_status: str


def accept_retry(
    session_factory: sessionmaker[Session],
    run_id: uuid.UUID,
    agent_id: str,
    *,
    judge_stage: JudgeStage,
    model_id: str,
    version_2_models: Mapping[str, str] = DEFAULT_VERSION_2_MODELS,
) -> AcceptedRetry:
    """Check eligibility and create the attempt in one transaction.

    The caller dispatches the returned attempt after this commits. The daily
    quota is not involved. An eligible request is still refused, with
    RunAlreadyActiveError, while another run is active.
    """
    with session_factory() as session, session.begin():
        lock_run_starts(session)
        run = lock_run(session, run_id)
        if run is None or agent_id not in AGENT_ROLE:
            raise RetryTargetNotFoundError
        latest = latest_attempts(session, run_id)
        reason = retry_refusal(run.run_status, agent_id, latest)
        if reason is not None:
            raise RetryNotEligibleError(reason)
        refuse_if_a_run_is_active(session)  # this run is settled, so it is another one

        model_id = model_for(
            run.tribunal_version, agent_id, model_id=model_id, version_2_models=version_2_models
        )
        is_judge = agent_id in JUDGE_IDS
        previous = latest.get(agent_id)
        if previous is not None:
            kind = "RETRY"
            execution = create_retry_attempt(session, previous, model_id=model_id)
        else:
            kind = "START"
            if is_judge:
                execution = create_judge_attempt(
                    session, run_id, agent_id, latest, judge_stage=judge_stage, model_id=model_id
                )
            else:
                execution = create_first_attempt(session, run_id, agent_id, model_id=model_id)

        add_run_event(
            session, run_id, "RETRY_REQUESTED",
            agent_id=agent_id, attempt_number=execution.attempt_number, kind=kind,
        )
        add_execution_event(session, execution, "RETRY_RECORDED", kind=kind)
        change_status(session, run, "JUDGES_RUNNING" if is_judge else "ADVOCATES_RUNNING")
        return AcceptedRetry(
            run_id, run.run_status, agent_id, kind,
            execution.id, execution.attempt_number, execution.execution_status,
        )
