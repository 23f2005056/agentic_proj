"""Startup reconciliation of interrupted runs (API_CONTRACT.md §11.1, ADR-009).

Assumes a single backend instance: at startup every unfinished run belongs to
the previous process. No provider call is made and nothing is replayed.
"""

from __future__ import annotations

import logging
import uuid

from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from app.agents.attempts import interrupt_attempt
from app.agents.registry import ALL_AGENTS
from app.db.models import ACTIVE_EXECUTION_STATUSES, CaseRun
from app.orchestration.lifecycle import (
    UNFINISHED_STATUSES,
    add_run_event,
    change_status,
    latest_attempts,
    lock_run,
)

logger = logging.getLogger(__name__)


def reconcile_interrupted_runs(session_factory: sessionmaker[Session]) -> int:
    """Interrupt every unfinished run, one transaction each. Returns the count."""
    with session_factory() as session:
        run_ids = session.scalars(
            select(CaseRun.id)
            .where(CaseRun.run_status.in_(UNFINISHED_STATUSES))
            .order_by(CaseRun.created_at, CaseRun.id)
        ).all()
    count = sum(_interrupt_run(session_factory, run_id) for run_id in run_ids)
    if count:
        logger.warning("Startup reconciliation interrupted %d unfinished run(s).", count)
    return count


def _interrupt_run(session_factory: sessionmaker[Session], run_id: uuid.UUID) -> bool:
    with session_factory() as session, session.begin():
        run = lock_run(session, run_id)
        if run is None or run.run_status not in UNFINISHED_STATUSES:
            return False
        # Only an agent's latest attempt can be active: a retry needs a terminal one.
        latest = latest_attempts(session, run_id)
        corrected = []
        for agent in ALL_AGENTS:
            attempt = latest.get(agent.agent_id)
            if attempt is not None and attempt.execution_status in ACTIVE_EXECUTION_STATUSES:
                interrupt_attempt(session, attempt)
                corrected.append(agent.agent_id)
        add_run_event(
            session, run_id, "RECONCILIATION_APPLIED",
            previous_status=run.run_status,
            corrected_agent_ids=corrected,
            agent_ids_without_attempt=[
                a.agent_id for a in ALL_AGENTS if a.agent_id not in latest
            ],
        )
        change_status(session, run, "INTERRUPTED")
        return True
