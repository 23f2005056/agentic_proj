"""Attempt records: creation, state transitions and their audit events.

Every function works on a caller-supplied session and never commits, so callers
decide the transaction. Run-level state, retry-endpoint rules that depend on the
run or on other agents (API_CONTRACT.md §10) and RETRY_* / RUN_* events belong to
the orchestration and endpoint milestones.
"""

from __future__ import annotations

import copy
import re
import uuid
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.agents.prompts import build_input_snapshot, compute_input_hash, sha256_text
from app.agents.registry import get_advocate
from app.db.models import AgentExecution, AuditEvent, CaseRun

PROVIDER_NAME = "openrouter"
RETRYABLE_STATUSES = ("FAILED", "TIMED_OUT", "INVALID_OUTPUT")
_TERMINAL_EVENTS = {
    "COMPLETED": "EXECUTION_COMPLETED",
    "FAILED": "EXECUTION_FAILED",
    "TIMED_OUT": "EXECUTION_TIMED_OUT",
    "INVALID_OUTPUT": "EXECUTION_INVALID_OUTPUT",
}
# Provider-reported names are external data: keep them only if they look like names.
_NAME = re.compile(r"[\w.:/@+() -]{1,200}")


class AttemptStateError(RuntimeError):
    """The attempt is missing or not in the state this operation requires."""


@dataclass(frozen=True)
class CallMetadata:
    """Provider metadata allowed in the terminal audit event, when available."""

    served_model: str | None = None
    served_provider: str | None = None
    input_tokens: int | None = None
    output_tokens: int | None = None
    total_tokens: int | None = None

    def as_event_data(self) -> dict[str, Any]:
        data: dict[str, Any] = {}
        for key in ("served_model", "served_provider"):
            value = getattr(self, key)
            if value is not None and _NAME.fullmatch(value):
                data[key] = value
        for key in ("input_tokens", "output_tokens", "total_tokens"):
            value = getattr(self, key)
            if value is not None:
                data[key] = value
        return data


@dataclass(frozen=True)
class AttemptResult:
    """The terminal outcome to record. Generated content is kept out of repr()."""

    execution_status: str
    error_code: str | None = None
    safe_error_message: str | None = None
    raw_output: str | None = field(default=None, repr=False)
    validated_output: dict[str, Any] | None = field(default=None, repr=False)
    issues: tuple[dict[str, str], ...] = ()
    metadata: CallMetadata = CallMetadata()


def _add_attempt(
    session: Session, run_id: uuid.UUID, agent_id: str, number: int, snapshot: dict[str, Any]
) -> AgentExecution:
    execution = AgentExecution(
        run_id=run_id,
        agent_id=agent_id,
        agent_role=get_advocate(agent_id).role,
        attempt_number=number,
        execution_status="PENDING",
        provider=snapshot["provider"],
        model_id=snapshot["model_id"],
        prompt_version=snapshot["prompt_version"],
        input_snapshot=snapshot,
        input_hash=compute_input_hash(
            snapshot["system_message"], snapshot["user_message"], snapshot["output_schema"]
        ),
    )
    session.add(execution)
    session.flush()
    return execution


def create_first_attempt(
    session: Session, run_id: uuid.UUID, agent_id: str, *, model_id: str
) -> AgentExecution:
    """Create attempt 1 as PENDING with its complete input snapshot."""
    snapshot = build_input_snapshot(agent_id, provider=PROVIDER_NAME, model_id=model_id)
    return _add_attempt(session, run_id, agent_id, 1, snapshot)


def create_retry_attempt(
    session: Session, previous: AgentExecution, *, model_id: str
) -> AgentExecution:
    """Create attempt 2 for a user-requested retry; ``previous`` is not changed.

    The snapshot is copied verbatim except provider and model_id (§7.7).
    """
    if previous.attempt_number != 1 or previous.execution_status not in RETRYABLE_STATUSES:
        raise AttemptStateError("The attempt cannot be retried.")
    snapshot = copy.deepcopy(previous.input_snapshot)
    snapshot["provider"] = PROVIDER_NAME
    snapshot["model_id"] = model_id
    return _add_attempt(session, previous.run_id, previous.agent_id, 2, snapshot)


def _lock_attempt(session: Session, execution_id: uuid.UUID, required: str) -> AgentExecution:
    """Lock the run row, then the attempt: one lock order everywhere (§7.7, §8.2)."""
    run_id = session.scalar(select(AgentExecution.run_id).where(AgentExecution.id == execution_id))
    if run_id is None:
        raise AttemptStateError("The attempt does not exist.")
    session.execute(select(CaseRun.id).where(CaseRun.id == run_id).with_for_update())
    execution = session.scalars(
        select(AgentExecution).where(AgentExecution.id == execution_id).with_for_update()
    ).one()
    if execution.execution_status != required:
        raise AttemptStateError(f"The attempt is not {required}.")
    return execution


def _add_event(session: Session, execution: AgentExecution, event_type: str, **data: Any) -> None:
    session.add(
        AuditEvent(
            run_id=execution.run_id,
            execution_id=execution.id,
            event_type=event_type,
            event_data={
                "agent_id": execution.agent_id,
                "attempt_number": execution.attempt_number,
                **data,
            },
        )
    )
    session.flush()  # event ids define the chronological order


def start_attempt(session: Session, execution_id: uuid.UUID) -> AgentExecution:
    """PENDING -> RUNNING."""
    execution = _lock_attempt(session, execution_id, "PENDING")
    get_advocate(execution.agent_id)  # refuse judges before changing anything
    execution.execution_status = "RUNNING"
    execution.started_at = datetime.now(timezone.utc)
    _add_event(session, execution, "EXECUTION_STARTED")
    return execution


def finish_attempt(
    session: Session, execution_id: uuid.UUID, result: AttemptResult
) -> AgentExecution:
    """RUNNING -> terminal, with audit events. A terminal record is never rewritten."""
    execution = _lock_attempt(session, execution_id, "RUNNING")
    execution.execution_status = result.execution_status
    execution.completed_at = datetime.now(timezone.utc)
    execution.error_code = result.error_code
    execution.safe_error_message = result.safe_error_message
    execution.raw_output = result.raw_output
    execution.output_hash = None if result.raw_output is None else sha256_text(result.raw_output)
    execution.validated_output = result.validated_output

    if result.execution_status == "COMPLETED":
        _add_event(session, execution, "VALIDATION_PASSED")
    elif result.execution_status == "INVALID_OUTPUT":
        _add_event(
            session, execution, "VALIDATION_FAILED",
            error_code=result.error_code, issues=list(result.issues),
        )
    error = {} if result.error_code is None else {"error_code": result.error_code}
    _add_event(
        session, execution, _TERMINAL_EVENTS[result.execution_status],
        **error,
        provider=execution.provider,
        requested_model=execution.model_id,
        **result.metadata.as_event_data(),
    )
    return execution
