"""Response bodies (API_CONTRACT.md §7), built from allow-listed fields.

``raw_output`` is never loaded here. The audit view returns an allow-listed
projection of ``input_snapshot`` without the two rendered prompt messages, which
stay in the database (§15.4).
"""

from __future__ import annotations

import uuid
from collections.abc import Mapping, Sequence
from datetime import datetime, timezone
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session, defer

from app.agents.attempts import RETRYABLE_STATUSES
from app.agents.canonical import CANONICAL_CHARGE_SHEET
from app.agents.registry import ALL_AGENTS, AdvocateDefinition, JudgeIdentity
from app.db.models import AgentExecution, AuditEvent, CaseRun
from app.orchestration.lifecycle import retry_refusal

CASE_TITLE = "The Judgment of Jon Snow"
ALLOWED_VERDICTS = ("JUSTIFIED", "NOT JUSTIFIED")
CENTRAL_QUESTIONS = (
    "Urgency", "Necessity", "Authority", "Motive", "Proportion", "Responsibility"
)
_SNAPSHOT_FIELDS = (
    "canonical_charge_sheet", "evidence_rules", "agent_profile_ref", "prompt_version",
    "output_schema", "provider", "model_id", "advocate_inputs",
)
_VALIDATION_STATUS = {"COMPLETED": "valid", "INVALID_OUTPUT": "invalid"}
_ORDER = {agent.agent_id: index for index, agent in enumerate(ALL_AGENTS)}


def timestamp(value: datetime | None) -> str | None:
    """ISO 8601 in UTC with a Z suffix. SQLite (tests) returns naive UTC values."""
    if value is None:
        return None
    if value.tzinfo is None:
        value = value.replace(tzinfo=timezone.utc)
    return value.astimezone(timezone.utc).isoformat().replace("+00:00", "Z")


def _identity(agent: AdvocateDefinition | JudgeIdentity) -> dict[str, str]:
    identity = {"agent_id": agent.agent_id, "name": agent.name, "role": agent.role}
    if isinstance(agent, AdvocateDefinition):
        identity["side"] = agent.side
    else:
        identity["framework"] = agent.framework
    return identity


def case_view(model_id: str, version_2_models: Mapping[str, str]) -> dict[str, Any]:
    """``versions`` names the models that a new run would use. A recorded run keeps
    the models it used, in its attempts."""
    return {
        "case_id": CANONICAL_CHARGE_SHEET["case_id"],
        "title": CASE_TITLE,
        **{k: v for k, v in CANONICAL_CHARGE_SHEET.items() if k != "case_id"},
        "allowed_verdicts": list(ALLOWED_VERDICTS),
        "central_questions": list(CENTRAL_QUESTIONS),
        "charge_sheet_template": {**CANONICAL_CHARGE_SHEET, "notes": ""},
        "agents": [_identity(agent) for agent in ALL_AGENTS],
        "versions": [
            {"version": 1, "models": {agent.agent_id: model_id for agent in ALL_AGENTS}},
            {"version": 2, "models": dict(version_2_models)},
        ],
    }


def _use_one_snapshot(session: Session) -> None:
    """Read run, attempts and events as of one moment, so that derived fields
    such as ``retry_eligible`` never mix two states."""
    if session.get_bind().dialect.name == "postgresql":
        session.connection(execution_options={"isolation_level": "REPEATABLE READ"})


def _load_attempts(session: Session, run_id: uuid.UUID) -> list[AgentExecution]:
    rows = session.scalars(
        select(AgentExecution)
        .where(AgentExecution.run_id == run_id)
        .options(defer(AgentExecution.raw_output, raiseload=True))
    )
    return sorted(rows, key=lambda row: (_ORDER[row.agent_id], row.attempt_number))


def run_list_view(
    session: Session, limit: int, offset: int, version: int | None = None
) -> dict[str, Any]:
    _use_one_snapshot(session)
    wanted = () if version is None else (CaseRun.tribunal_version == version,)
    runs = session.scalars(
        select(CaseRun)
        .where(*wanted)
        .order_by(CaseRun.created_at.desc(), CaseRun.id.desc())
        .limit(limit)
        .offset(offset)
    ).all()
    statuses: dict[uuid.UUID, list[tuple[str, str]]] = {run.id: [] for run in runs}
    rows = session.execute(
        select(AgentExecution.run_id, AgentExecution.agent_id, AgentExecution.execution_status)
        .where(AgentExecution.run_id.in_(statuses))
        .order_by(AgentExecution.attempt_number)
    )
    for run_id, agent_id, status in rows:
        statuses[run_id].append((agent_id, status))
    return {
        "runs": [
            {
                "run_id": str(run.id),
                "case_id": run.case_id,
                "tribunal_version": run.tribunal_version,
                "run_status": run.run_status,
                "created_at": timestamp(run.created_at),
                "updated_at": timestamp(run.updated_at),
                "completed_at": timestamp(run.completed_at),
                "agent_summary": _agent_summary(statuses[run.id]),
            }
            for run in runs
        ],
        "total": session.scalar(select(func.count()).select_from(CaseRun).where(*wanted)),
        "limit": limit,
        "offset": offset,
    }


def _agent_summary(attempts: Sequence[tuple[str, str]]) -> dict[str, int]:
    latest = list(dict(attempts).values())  # ordered by attempt, so the last one wins
    return {
        "total": len(ALL_AGENTS),
        "completed": latest.count("COMPLETED"),
        "unsuccessful": sum(status in RETRYABLE_STATUSES for status in latest),
        "attempts_total": len(attempts),
    }


def run_view(session: Session, run_id: uuid.UUID) -> dict[str, Any] | None:
    _use_one_snapshot(session)
    run = session.get(CaseRun, run_id)
    if run is None:
        return None
    attempts = _load_attempts(session, run_id)
    latest = {row.agent_id: row for row in attempts}

    agents = []
    for agent in ALL_AGENTS:
        own = [row for row in attempts if row.agent_id == agent.agent_id]
        eligible = retry_refusal(run.run_status, agent.agent_id, latest) is None
        agents.append(
            {
                **_identity(agent),
                "current_status": own[-1].execution_status if own else "PENDING",
                "attempt_count": len(own),
                "retry_eligible": eligible,
                "next_attempt_number": len(own) + 1 if eligible else None,
                "attempts": [_attempt(row) for row in own],
            }
        )
    return {
        "run": {
            "run_id": str(run.id),
            "case_id": run.case_id,
            "tribunal_version": run.tribunal_version,
            "run_status": run.run_status,
            "charge_sheet": run.charge_sheet_snapshot,
            "retryable_agent_ids": [a["agent_id"] for a in agents if a["retry_eligible"]],
            "created_at": timestamp(run.created_at),
            "updated_at": timestamp(run.updated_at),
            "completed_at": timestamp(run.completed_at),
        },
        "agents": agents,
    }


def _attempt(row: AgentExecution) -> dict[str, Any]:
    return {
        "execution_id": str(row.id),
        "attempt_number": row.attempt_number,
        "execution_status": row.execution_status,
        "provider": row.provider,
        "model_id": row.model_id,
        "prompt_version": row.prompt_version,
        "started_at": timestamp(row.started_at),
        "completed_at": timestamp(row.completed_at),
        "validation_status": _VALIDATION_STATUS.get(row.execution_status),
        "validated_output": row.validated_output,
        "error_code": row.error_code,
        "safe_error_message": row.safe_error_message,
    }


def audit_view(
    session: Session, run_id: uuid.UUID, limit: int, offset: int
) -> dict[str, Any] | None:
    _use_one_snapshot(session)
    run = session.get(CaseRun, run_id)
    if run is None:
        return None
    of_run = AuditEvent.run_id == run_id
    events = session.scalars(
        select(AuditEvent).where(of_run).order_by(AuditEvent.id).limit(limit).offset(offset)
    )
    return {
        "run_id": str(run.id),
        "tribunal_version": run.tribunal_version,
        "run_status": run.run_status,
        "charge_sheet": run.charge_sheet_snapshot,
        "events": [
            {
                "id": event.id,
                "execution_id": None if event.execution_id is None else str(event.execution_id),
                "event_type": event.event_type,
                "event_data": event.event_data,
                "created_at": timestamp(event.created_at),
            }
            for event in events
        ],
        "total": session.scalar(select(func.count()).select_from(AuditEvent).where(of_run)),
        "limit": limit,
        "offset": offset,
        "executions": [
            {
                **_attempt(row),
                "agent_id": row.agent_id,
                "agent_role": row.agent_role,
                "stage": "JUDICIAL" if row.agent_role == "judge" else "ADVOCATE",
                "input_hash": row.input_hash,
                "output_hash": row.output_hash,
                "input_snapshot": {
                    k: row.input_snapshot[k] for k in _SNAPSHOT_FIELDS if k in row.input_snapshot
                },
            }
            for row in _load_attempts(session, run_id)
        ],
    }
