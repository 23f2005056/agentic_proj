"""Initial schema: case_runs, agent_executions, audit_events.

Revision ID: 0001
Revises:
Create Date: 2026-12-20
"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = "0001"
down_revision = None
branch_labels = None
depends_on = None

JSON_TYPE = sa.JSON(none_as_null=True).with_variant(postgresql.JSONB(none_as_null=True), "postgresql")
BIGINT_PK = sa.BigInteger().with_variant(sa.Integer(), "sqlite")

RUN_STATUSES = (
    "'CREATED', 'ADVOCATES_RUNNING', 'JUDGES_RUNNING', 'COMPLETED', 'INCOMPLETE', "
    "'FAILED', 'INTERRUPTED'"
)
EXECUTION_STATUSES = "'PENDING', 'RUNNING', 'COMPLETED', 'FAILED', 'TIMED_OUT', 'INVALID_OUTPUT'"
AGENT_IDS = "'ADV-01', 'ADV-02', 'ADV-03', 'ADV-04', 'JUD-01', 'JUD-02', 'JUD-03'"
AGENT_ROLES = "'defence_advocate', 'prosecution_advocate', 'judge'"
EVENT_TYPES = (
    "'RUN_CREATED', 'RUN_STATUS_CHANGED', 'EXECUTION_STARTED', 'EXECUTION_COMPLETED', "
    "'EXECUTION_FAILED', 'EXECUTION_TIMED_OUT', 'EXECUTION_INVALID_OUTPUT', "
    "'VALIDATION_PASSED', 'VALIDATION_FAILED', 'RETRY_REQUESTED', 'RETRY_RECORDED', "
    "'RECONCILIATION_APPLIED'"
)
ACTIVE = "execution_status IN ('PENDING', 'RUNNING')"


def upgrade() -> None:
    op.create_table(
        "case_runs",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("case_id", sa.Text(), nullable=False),
        sa.Column("run_status", sa.Text(), server_default="CREATED", nullable=False),
        sa.Column("charge_sheet_snapshot", JSON_TYPE, nullable=False),
        sa.Column("idempotency_key", sa.Text(), nullable=True),
        sa.Column("request_hash", sa.Text(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("completed_at", sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint("case_id = 'TRB-JS-001'", name=op.f("ck_case_runs_case_id")),
        sa.CheckConstraint(f"run_status IN ({RUN_STATUSES})", name=op.f("ck_case_runs_run_status")),
        sa.CheckConstraint(
            "(run_status = 'COMPLETED') = (completed_at IS NOT NULL)",
            name=op.f("ck_case_runs_completed_at"),
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_case_runs")),
        sa.UniqueConstraint("idempotency_key", name=op.f("uq_case_runs_idempotency_key")),
    )
    op.create_index("idx_case_runs_created_at", "case_runs", [sa.text("created_at DESC")])
    op.create_index("idx_case_runs_run_status", "case_runs", ["run_status"])

    op.create_table(
        "agent_executions",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("run_id", sa.Uuid(), nullable=False),
        sa.Column("agent_id", sa.Text(), nullable=False),
        sa.Column("agent_role", sa.Text(), nullable=False),
        sa.Column("attempt_number", sa.SmallInteger(), nullable=False),
        sa.Column("execution_status", sa.Text(), server_default="PENDING", nullable=False),
        sa.Column("provider", sa.Text(), nullable=False),
        sa.Column("model_id", sa.Text(), nullable=False),
        sa.Column("prompt_version", sa.Text(), nullable=False),
        sa.Column("input_snapshot", JSON_TYPE, nullable=False),
        sa.Column("input_hash", sa.Text(), nullable=False),
        sa.Column("raw_output", sa.Text(), nullable=True),
        sa.Column("output_hash", sa.Text(), nullable=True),
        sa.Column("validated_output", JSON_TYPE, nullable=True),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("completed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("error_code", sa.Text(), nullable=True),
        sa.Column("safe_error_message", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.CheckConstraint(f"agent_id IN ({AGENT_IDS})", name=op.f("ck_agent_executions_agent_id")),
        sa.CheckConstraint(f"agent_role IN ({AGENT_ROLES})", name=op.f("ck_agent_executions_agent_role")),
        sa.CheckConstraint(
            "(agent_id IN ('ADV-01', 'ADV-02') AND agent_role = 'defence_advocate') "
            "OR (agent_id IN ('ADV-03', 'ADV-04') AND agent_role = 'prosecution_advocate') "
            "OR (agent_id IN ('JUD-01', 'JUD-02', 'JUD-03') AND agent_role = 'judge')",
            name=op.f("ck_agent_executions_agent_role_matches_agent"),
        ),
        sa.CheckConstraint("attempt_number IN (1, 2)", name=op.f("ck_agent_executions_attempt_number")),
        sa.CheckConstraint(
            f"execution_status IN ({EXECUTION_STATUSES})", name=op.f("ck_agent_executions_execution_status")
        ),
        sa.CheckConstraint(
            "(execution_status = 'COMPLETED') = (validated_output IS NOT NULL)",
            name=op.f("ck_agent_executions_validated_output"),
        ),
        sa.CheckConstraint(
            "(execution_status IN ('PENDING', 'RUNNING')) = (completed_at IS NULL)",
            name=op.f("ck_agent_executions_completed_at"),
        ),
        sa.ForeignKeyConstraint(
            ["run_id"], ["case_runs.id"], name=op.f("fk_agent_executions_run_id_case_runs"), ondelete="RESTRICT"
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_agent_executions")),
        sa.UniqueConstraint("run_id", "agent_id", "attempt_number", name="uq_agent_executions_attempt"),
    )
    op.create_index(
        "uq_agent_executions_one_active",
        "agent_executions",
        ["run_id", "agent_id"],
        unique=True,
        postgresql_where=sa.text(ACTIVE),
        sqlite_where=sa.text(ACTIVE),
    )
    op.create_index(
        "idx_agent_executions_run", "agent_executions", ["run_id", "agent_id", "attempt_number"]
    )
    op.create_index("idx_agent_executions_status", "agent_executions", ["execution_status"])

    op.create_table(
        "audit_events",
        sa.Column("id", BIGINT_PK, autoincrement=True, nullable=False),
        sa.Column("run_id", sa.Uuid(), nullable=False),
        sa.Column("execution_id", sa.Uuid(), nullable=True),
        sa.Column("event_type", sa.String(), nullable=False),
        sa.Column("event_data", JSON_TYPE, nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.CheckConstraint(f"event_type IN ({EVENT_TYPES})", name=op.f("ck_audit_events_event_type")),
        sa.ForeignKeyConstraint(
            ["run_id"], ["case_runs.id"], name=op.f("fk_audit_events_run_id_case_runs"), ondelete="RESTRICT"
        ),
        sa.ForeignKeyConstraint(
            ["execution_id"],
            ["agent_executions.id"],
            name=op.f("fk_audit_events_execution_id_agent_executions"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_audit_events")),
    )
    op.create_index("idx_audit_events_run_id", "audit_events", ["run_id", "id"])
    op.create_index(
        "idx_audit_events_execution",
        "audit_events",
        ["execution_id"],
        postgresql_where=sa.text("execution_id IS NOT NULL"),
        sqlite_where=sa.text("execution_id IS NOT NULL"),
    )


def downgrade() -> None:
    op.drop_table("audit_events")
    op.drop_table("agent_executions")
    op.drop_table("case_runs")
