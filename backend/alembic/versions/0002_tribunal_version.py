"""Record which version of the Tribunal a run belongs to.

Every run recorded before this revision used one model for all seven agents, which
is Version 1, so the default is right for them.

Revision ID: 0002
Revises: 0001
Create Date: 2026-12-28
"""
from alembic import op

revision = "0002"
down_revision = "0001"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # One statement that PostgreSQL and SQLite (tests) both accept.
    op.execute(
        "ALTER TABLE case_runs ADD COLUMN tribunal_version SMALLINT DEFAULT 1 NOT NULL "
        "CONSTRAINT ck_case_runs_tribunal_version CHECK (tribunal_version IN (1, 2))"
    )


def downgrade() -> None:
    op.execute("ALTER TABLE case_runs DROP COLUMN tribunal_version")
