"""ORM models for the three core tables (API_CONTRACT.md §15).

PostgreSQL is the deployment database. JSON columns are JSONB on PostgreSQL and
plain JSON elsewhere (SQLite is used only by the automated tests). The Alembic
migrations must stay in step with these definitions; a test compares the two.
"""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import (
    BigInteger,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    JSON,
    SmallInteger,
    String,
    Text,
    UniqueConstraint,
    Uuid,
    func,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base

CASE_ID = "TRB-JS-001"

RUN_STATUSES = (
    "CREATED",
    "ADVOCATES_RUNNING",
    "JUDGES_RUNNING",
    "COMPLETED",
    "INCOMPLETE",
    "FAILED",
    "INTERRUPTED",
)
EXECUTION_STATUSES = (
    "PENDING",
    "RUNNING",
    "COMPLETED",
    "FAILED",
    "TIMED_OUT",
    "INVALID_OUTPUT",
)
ACTIVE_EXECUTION_STATUSES = ("PENDING", "RUNNING")
AGENT_IDS = ("ADV-01", "ADV-02", "ADV-03", "ADV-04", "JUD-01", "JUD-02", "JUD-03")
AGENT_ROLES = ("defence_advocate", "prosecution_advocate", "judge")
EVENT_TYPES = (
    "RUN_CREATED",
    "RUN_STATUS_CHANGED",
    "EXECUTION_STARTED",
    "EXECUTION_COMPLETED",
    "EXECUTION_FAILED",
    "EXECUTION_TIMED_OUT",
    "EXECUTION_INVALID_OUTPUT",
    "VALIDATION_PASSED",
    "VALIDATION_FAILED",
    "RETRY_REQUESTED",
    "RETRY_RECORDED",
    "RECONCILIATION_APPLIED",
)


def _in_list(column: str, values: tuple[str, ...]) -> str:
    return f"{column} IN ({', '.join(repr(v) for v in values)})"


# none_as_null: Python None is stored as SQL NULL, never as JSON 'null'.
JsonType = JSON(none_as_null=True).with_variant(JSONB(none_as_null=True), "postgresql")
# BIGSERIAL on PostgreSQL; SQLite needs INTEGER for an auto-incrementing key.
BigIntPk = BigInteger().with_variant(Integer(), "sqlite")


class CaseRun(Base):
    __tablename__ = "case_runs"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    case_id: Mapped[str] = mapped_column(Text, nullable=False)
    # 1: one model plays all seven agents. 2: seven different models.
    tribunal_version: Mapped[int] = mapped_column(
        SmallInteger, nullable=False, default=1, server_default="1"
    )
    run_status: Mapped[str] = mapped_column(
        Text, nullable=False, default="CREATED", server_default="CREATED"
    )
    charge_sheet_snapshot: Mapped[dict[str, Any]] = mapped_column(JsonType, nullable=False)
    idempotency_key: Mapped[str | None] = mapped_column(Text, nullable=True, unique=True)
    request_hash: Mapped[str] = mapped_column(Text, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now(), onupdate=func.now()
    )
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    executions: Mapped[list["AgentExecution"]] = relationship(back_populates="run")
    events: Mapped[list["AuditEvent"]] = relationship(back_populates="run")

    __table_args__ = (
        CheckConstraint(f"case_id = '{CASE_ID}'", name="case_id"),
        CheckConstraint("tribunal_version IN (1, 2)", name="tribunal_version"),
        CheckConstraint(_in_list("run_status", RUN_STATUSES), name="run_status"),
        CheckConstraint(
            "(run_status = 'COMPLETED') = (completed_at IS NOT NULL)", name="completed_at"
        ),
        Index("idx_case_runs_created_at", created_at.desc()),
        Index("idx_case_runs_run_status", "run_status"),
    )


class AgentExecution(Base):
    __tablename__ = "agent_executions"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    run_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("case_runs.id", ondelete="RESTRICT"), nullable=False
    )
    agent_id: Mapped[str] = mapped_column(Text, nullable=False)
    agent_role: Mapped[str] = mapped_column(Text, nullable=False)
    attempt_number: Mapped[int] = mapped_column(SmallInteger, nullable=False)
    execution_status: Mapped[str] = mapped_column(
        Text, nullable=False, default="PENDING", server_default="PENDING"
    )
    provider: Mapped[str] = mapped_column(Text, nullable=False)
    model_id: Mapped[str] = mapped_column(Text, nullable=False)
    prompt_version: Mapped[str] = mapped_column(Text, nullable=False)
    input_snapshot: Mapped[dict[str, Any]] = mapped_column(JsonType, nullable=False)
    input_hash: Mapped[str] = mapped_column(Text, nullable=False)
    raw_output: Mapped[str | None] = mapped_column(Text, nullable=True)
    output_hash: Mapped[str | None] = mapped_column(Text, nullable=True)
    validated_output: Mapped[dict[str, Any] | None] = mapped_column(JsonType, nullable=True)
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    error_code: Mapped[str | None] = mapped_column(Text, nullable=True)
    safe_error_message: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )

    run: Mapped[CaseRun] = relationship(back_populates="executions")
    events: Mapped[list["AuditEvent"]] = relationship(back_populates="execution")

    __table_args__ = (
        CheckConstraint(_in_list("agent_id", AGENT_IDS), name="agent_id"),
        CheckConstraint(_in_list("agent_role", AGENT_ROLES), name="agent_role"),
        CheckConstraint(
            "(agent_id IN ('ADV-01', 'ADV-02') AND agent_role = 'defence_advocate') "
            "OR (agent_id IN ('ADV-03', 'ADV-04') AND agent_role = 'prosecution_advocate') "
            "OR (agent_id IN ('JUD-01', 'JUD-02', 'JUD-03') AND agent_role = 'judge')",
            name="agent_role_matches_agent",
        ),
        CheckConstraint("attempt_number IN (1, 2)", name="attempt_number"),
        CheckConstraint(_in_list("execution_status", EXECUTION_STATUSES), name="execution_status"),
        CheckConstraint(
            "(execution_status = 'COMPLETED') = (validated_output IS NOT NULL)",
            name="validated_output",
        ),
        CheckConstraint(
            "(execution_status IN ('PENDING', 'RUNNING')) = (completed_at IS NULL)",
            name="completed_at",
        ),
        UniqueConstraint("run_id", "agent_id", "attempt_number", name="uq_agent_executions_attempt"),
        Index(
            "uq_agent_executions_one_active",
            "run_id",
            "agent_id",
            unique=True,
            postgresql_where="execution_status IN ('PENDING', 'RUNNING')",
            sqlite_where="execution_status IN ('PENDING', 'RUNNING')",
        ),
        Index("idx_agent_executions_run", "run_id", "agent_id", "attempt_number"),
        Index("idx_agent_executions_status", "execution_status"),
    )


class AuditEvent(Base):
    __tablename__ = "audit_events"

    # BIGSERIAL per API_CONTRACT.md §15.3: the id defines chronological order.
    id: Mapped[int] = mapped_column(BigIntPk, primary_key=True, autoincrement=True)
    run_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("case_runs.id", ondelete="RESTRICT"), nullable=False
    )
    execution_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid, ForeignKey("agent_executions.id", ondelete="RESTRICT"), nullable=True
    )
    event_type: Mapped[str] = mapped_column(String, nullable=False)
    event_data: Mapped[dict[str, Any]] = mapped_column(JsonType, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )

    run: Mapped[CaseRun] = relationship(back_populates="events")
    execution: Mapped[AgentExecution | None] = relationship(back_populates="events")

    __table_args__ = (
        CheckConstraint(_in_list("event_type", EVENT_TYPES), name="event_type"),
        Index("idx_audit_events_run_id", "run_id", "id"),
        Index(
            "idx_audit_events_execution",
            "execution_id",
            postgresql_where="execution_id IS NOT NULL",
            sqlite_where="execution_id IS NOT NULL",
        ),
    )
