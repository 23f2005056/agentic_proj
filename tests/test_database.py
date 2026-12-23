import io
import uuid
from types import SimpleNamespace

import pytest
from alembic import command
from alembic.autogenerate import compare_metadata
from alembic.runtime.migration import MigrationContext
from fastapi.testclient import TestClient
from sqlalchemy import inspect, select, text
from sqlalchemy.dialects import postgresql
from sqlalchemy.exc import IntegrityError
from sqlalchemy.schema import CreateIndex, CreateTable

from app.config import Settings
from app.db import models
from app.db.models import AgentExecution, AuditEvent, Base, CaseRun
from app.db.session import (
    DatabaseNotConfiguredError,
    build_engine,
    check_database,
    create_db_engine,
    get_session,
)
from app.main import create_app
from conftest import alembic_config

SNAPSHOT = {"case_id": "TRB-JS-001", "notes": None}


def make_run(**kw) -> CaseRun:
    values = dict(case_id="TRB-JS-001", charge_sheet_snapshot=SNAPSHOT, request_hash="h" * 64)
    values.update(kw)
    return CaseRun(**values)


def make_exec(run_id, agent_id="ADV-01", role="defence_advocate", attempt=1, status="PENDING", **kw):
    values = dict(
        run_id=run_id, agent_id=agent_id, agent_role=role, attempt_number=attempt,
        execution_status=status, provider="openrouter", model_id="qwen/qwen4-35b-a3b",
        prompt_version="1.0.0", input_snapshot={"system_message": "s", "user_message": "u"},
        input_hash="sha256:abc",
    )
    values.update(kw)
    return AgentExecution(**values)


def add_commit(session, *objs):
    session.add_all(objs)
    session.commit()


def must_fail(session, *objs):
    session.add_all(objs)
    with pytest.raises(IntegrityError):
        session.commit()
    session.rollback()


@pytest.fixture
def run(session):
    r = make_run()
    add_commit(session, r)
    return r


# 1-3: creation and retrieval
def test_case_run_create_and_retrieve(session):
    r = make_run(idempotency_key="key-1")
    add_commit(session, r)
    got = session.get(CaseRun, r.id)
    assert isinstance(got.id, uuid.UUID)
    assert got.run_status == "CREATED"
    assert got.created_at is not None and got.updated_at is not None
    assert got.completed_at is None and got.idempotency_key == "key-1"


def test_agent_execution_create_and_retrieve(session, run):
    e = make_exec(run.id)
    add_commit(session, e)
    got = session.get(AgentExecution, e.id)
    assert got.execution_status == "PENDING" and got.attempt_number == 1
    assert got.raw_output is None and got.validated_output is None and got.created_at


def test_audit_event_create_and_retrieve(session, run):
    ev = AuditEvent(run_id=run.id, event_type="RUN_CREATED", event_data={"case_id": "TRB-JS-001"})
    add_commit(session, ev)
    got = session.get(AuditEvent, ev.id)
    assert isinstance(got.id, int) and got.event_data == {"case_id": "TRB-JS-001"}


def test_audit_events_keep_insertion_order(session, run):
    for t in ("RUN_CREATED", "RUN_STATUS_CHANGED", "RETRY_REQUESTED"):
        add_commit(session, AuditEvent(run_id=run.id, event_type=t, event_data={}))
    rows = session.scalars(select(AuditEvent).order_by(AuditEvent.id)).all()
    assert [r.event_type for r in rows] == ["RUN_CREATED", "RUN_STATUS_CHANGED", "RETRY_REQUESTED"]


# 4: foreign keys
def test_foreign_keys_and_relationships(session, run):
    e = make_exec(run.id)
    add_commit(session, e)
    ev = AuditEvent(run_id=run.id, execution_id=e.id, event_type="EXECUTION_STARTED", event_data={})
    add_commit(session, ev)
    assert session.get(CaseRun, run.id).executions[0].id == e.id
    assert session.get(AuditEvent, ev.id).execution.id == e.id
    assert len(session.get(CaseRun, run.id).events) == 1


def test_foreign_keys_are_enforced(session, run):
    must_fail(session, make_exec(uuid.uuid4()))
    must_fail(session, AuditEvent(run_id=uuid.uuid4(), event_type="RUN_CREATED", event_data={}))
    must_fail(session, AuditEvent(run_id=run.id, execution_id=uuid.uuid4(),
                                  event_type="RUN_CREATED", event_data={}))


def test_referenced_rows_cannot_be_deleted(session, run):
    e = make_exec(run.id)
    add_commit(session, e)
    with pytest.raises(IntegrityError):
        session.execute(text("DELETE FROM case_runs"))
    session.rollback()


# 5: unique attempt
def test_unique_attempt_constraint(session, run):
    add_commit(session, make_exec(run.id, status="FAILED", completed_at=_now()))
    must_fail(session, make_exec(run.id, status="FAILED", completed_at=_now()))


def test_unique_idempotency_key(session):
    add_commit(session, make_run(idempotency_key="k"))
    must_fail(session, make_run(idempotency_key="k"))
    add_commit(session, make_run(), make_run())  # several NULL keys are allowed


# 6: run states
@pytest.mark.parametrize("status", models.RUN_STATUSES)
def test_valid_run_statuses_accepted(session, status):
    done = _now() if status == "COMPLETED" else None
    add_commit(session, make_run(run_status=status, completed_at=done))


@pytest.mark.parametrize("status", ["RUNNING", "created", "DONE", ""])
def test_invalid_run_status_rejected(session, status):
    must_fail(session, make_run(run_status=status))


def test_run_case_id_restricted(session):
    must_fail(session, make_run(case_id="OTHER"))


def test_run_completed_at_only_when_completed(session):
    must_fail(session, make_run(run_status="COMPLETED"))
    must_fail(session, make_run(run_status="INCOMPLETE", completed_at=_now()))


# 7: execution states
@pytest.mark.parametrize("status", models.EXECUTION_STATUSES)
def test_valid_execution_statuses_accepted(session, run, status):
    active = status in ("PENDING", "RUNNING")
    add_commit(session, make_exec(
        run.id, status=status,
        completed_at=None if active else _now(),
        validated_output={"ok": True} if status == "COMPLETED" else None,
    ))


@pytest.mark.parametrize("status", ["INTERRUPTED", "pending", "DONE"])
def test_invalid_execution_status_rejected(session, run, status):
    must_fail(session, make_exec(run.id, status=status))


def test_agent_identity_and_role_restricted(session, run):
    must_fail(session, make_exec(run.id, agent_id="ADV-05"))
    must_fail(session, make_exec(run.id, role="referee"))
    must_fail(session, make_exec(run.id, agent_id="ADV-01", role="judge"))
    must_fail(session, make_exec(run.id, agent_id="JUD-01", role="defence_advocate"))
    add_commit(session, make_exec(run.id, agent_id="JUD-03", role="judge"))


def test_validated_output_and_completed_at_constraints(session, run):
    must_fail(session, make_exec(run.id, status="COMPLETED", completed_at=_now()))  # no output
    must_fail(session, make_exec(run.id, status="FAILED", completed_at=_now(),
                                 validated_output={"x": 1}))
    must_fail(session, make_exec(run.id, status="FAILED"))  # terminal needs completed_at
    must_fail(session, make_exec(run.id, status="RUNNING", completed_at=_now()))


# 8: attempt numbers
@pytest.mark.parametrize("n", [0, 3, -1])
def test_attempt_number_restricted(session, run, n):
    must_fail(session, make_exec(run.id, attempt=n))


# 9-10: one active attempt
def test_at_most_one_active_attempt_per_agent_and_run(session, run):
    add_commit(session, make_exec(run.id, status="PENDING"))
    must_fail(session, make_exec(run.id, attempt=2, status="RUNNING", started_at=_now()))


def test_new_attempt_allowed_after_previous_is_terminal(session, run):
    add_commit(session, make_exec(run.id, status="FAILED", completed_at=_now(),
                                  error_code="PROCESS_INTERRUPTED"))
    add_commit(session, make_exec(run.id, attempt=2, status="PENDING"))
    rows = session.scalars(select(AgentExecution).order_by(AgentExecution.attempt_number)).all()
    assert [r.attempt_number for r in rows] == [1, 2]


def test_multiple_agents_can_be_active_in_the_same_run(session, run):
    for agent, role in [("ADV-01", "defence_advocate"), ("ADV-02", "defence_advocate"),
                        ("ADV-03", "prosecution_advocate"), ("ADV-04", "prosecution_advocate")]:
        add_commit(session, make_exec(run.id, agent_id=agent, role=role, status="PENDING"))
    assert len(session.scalars(select(AgentExecution)).all()) == 4


def test_active_attempts_in_different_runs_do_not_conflict(session):
    r1, r2 = make_run(), make_run()
    add_commit(session, r1, r2)
    add_commit(session, make_exec(r1.id), make_exec(r2.id))


# 11-12: JSON and nullable execution id
def test_json_snapshot_persistence(session, run):
    snap = {"canonical_charge_sheet": {"case_id": "TRB-JS-001"}, "output_schema": {"a": [1, 2]},
            "system_message": "ünïcode \"quotes\"", "advocate_inputs": [{"agent_id": "ADV-01"}]}
    e = make_exec(run.id, input_snapshot=snap, status="COMPLETED", completed_at=_now(),
                  validated_output={"verdict": "JUSTIFIED"})
    add_commit(session, e)
    session.expire_all()
    got = session.get(AgentExecution, e.id)
    assert got.input_snapshot == snap and got.validated_output == {"verdict": "JUSTIFIED"}


def test_none_is_stored_as_sql_null_not_json_null(session, run):
    e = make_exec(run.id)
    add_commit(session, e)
    assert session.execute(text("SELECT validated_output IS NULL FROM agent_executions")).scalar() == 1


def test_run_level_audit_event_has_null_execution_id(session, run):
    ev = AuditEvent(run_id=run.id, event_type="RUN_STATUS_CHANGED", event_data={"to": "FAILED"})
    add_commit(session, ev)
    assert session.get(AuditEvent, ev.id).execution_id is None


def test_audit_event_type_restricted(session, run):
    must_fail(session, AuditEvent(run_id=run.id, event_type="SOMETHING_ELSE", event_data={}))
    for t in models.EVENT_TYPES:
        add_commit(session, AuditEvent(run_id=run.id, event_type=t, event_data={}))


# 13: session cleanup
def test_session_dependency_closes_session_and_returns_connection(tmp_path):
    engine = build_engine(f"sqlite:///{tmp_path / 's.db'}")
    app = create_app(Settings(_env_file=None))
    app.state.engine = engine
    gen = get_session(SimpleNamespace(app=app))
    s = next(gen)
    s.execute(text("SELECT 1"))
    assert engine.pool.checkedout() == 1
    gen.close()
    assert engine.pool.checkedout() == 0
    engine.dispose()


def test_session_dependency_rolls_back_on_error(tmp_path):
    engine = build_engine(f"sqlite:///{tmp_path / 's.db'}")
    app = create_app(Settings(_env_file=None))
    app.state.engine = engine
    gen = get_session(SimpleNamespace(app=app))
    next(gen)
    with pytest.raises(ValueError):
        gen.throw(ValueError("boom"))
    assert engine.pool.checkedout() == 0
    engine.dispose()


# 14: missing DATABASE_URL
def test_missing_database_url_fails_clearly_and_safely():
    settings = Settings(_env_file=None)
    with pytest.raises(DatabaseNotConfiguredError, match="DATABASE_URL is not configured"):
        create_db_engine(settings)
    app = create_app(settings)
    with pytest.raises(DatabaseNotConfiguredError):
        next(get_session(SimpleNamespace(app=app)))


def test_invalid_database_url_errors_do_not_leak_credentials():
    secret = "SuperSecretPassw0rd"
    for url in (f"mysql://user:{secret}@host/db", f"not a url {secret}"):
        with pytest.raises(DatabaseNotConfiguredError) as exc:
            create_db_engine(Settings(_env_file=None, database_url=url))
        assert secret not in str(exc.value) and "host" not in str(exc.value)


def test_postgres_engine_is_lazy_and_does_not_connect():
    url = "postgresql+psycopg://user:pw@unreachable.invalid:5432/db"
    engine = create_db_engine(Settings(_env_file=None, database_url=url))  # no connection made
    assert engine.dialect.name == "postgresql" and engine.dialect.driver == "psycopg"
    assert "pw" not in repr(engine)
    engine.dispose()


def test_importing_the_app_does_not_create_an_engine():
    app = create_app(Settings(_env_file=None))
    assert app.state.engine is None


# 15: health
def test_health_reports_database_truthfully(tmp_path):
    app = create_app(Settings(_env_file=None))
    with TestClient(app) as c:
        assert c.get("/api/health").json() == {"status": "ok", "database": "unavailable"}
    app.state.engine = build_engine(f"sqlite:///{tmp_path / 'h.db'}")
    with TestClient(app) as c:
        assert c.get("/api/health").json() == {"status": "ok", "database": "ok"}


def test_health_does_not_leak_when_database_unreachable():
    """The database is lost after startup; a failed startup is covered in test_startup.py."""
    url = "postgresql+psycopg://user:SECRETPW@127.0.0.1:1/db"
    app = create_app(Settings(_env_file=None))
    with TestClient(app) as c:
        app.state.engine = build_engine(url)
        r = c.get("/api/health")
    assert r.json() == {"status": "ok", "database": "unavailable"}
    assert "SECRETPW" not in r.text


def test_check_database_without_engine_is_false():
    assert check_database(None) is False


# Alembic / model agreement
def test_migration_matches_models(engine):
    with engine.connect() as connection:
        diff = compare_metadata(MigrationContext.configure(connection), Base.metadata)
    assert diff == []


def test_migrated_schema_has_expected_tables_and_indexes(engine):
    insp = inspect(engine)
    assert {"case_runs", "agent_executions", "audit_events"} <= set(insp.get_table_names())
    assert {i["name"] for i in insp.get_indexes("agent_executions")} >= {
        "uq_agent_executions_one_active", "idx_agent_executions_run", "idx_agent_executions_status"}
    assert {c["name"] for c in insp.get_unique_constraints("agent_executions")} == {
        "uq_agent_executions_attempt"}


def test_downgrade_removes_tables(tmp_path):
    eng = build_engine(f"sqlite:///{tmp_path / 'd.db'}")
    cfg = alembic_config()
    with eng.begin() as connection:
        cfg.attributes["connection"] = connection
        command.upgrade(cfg, "head")
        command.downgrade(cfg, "base")
    assert set(inspect(eng).get_table_names()) <= {"alembic_version"}
    eng.dispose()


def test_postgresql_ddl_renders_with_postgresql_features():
    dialect = postgresql.dialect()
    ddl = "\n".join(str(CreateTable(t).compile(dialect=dialect)) for t in Base.metadata.sorted_tables)
    assert "JSONB" in ddl and "UUID" in ddl and "BIGSERIAL" in ddl and "TIMESTAMP WITH TIME ZONE" in ddl
    index = next(i for i in AgentExecution.__table__.indexes if i.name == "uq_agent_executions_one_active")
    rendered = str(CreateIndex(index).compile(dialect=dialect))
    assert "UNIQUE" in rendered and "WHERE execution_status IN ('PENDING', 'RUNNING')" in rendered


def test_offline_postgresql_migration_sql(monkeypatch):
    monkeypatch.setenv("DATABASE_URL", "postgresql+psycopg://user:pw@db.invalid/db")
    cfg = alembic_config()
    cfg.output_buffer = io.StringIO()
    command.upgrade(cfg, "head", sql=True)
    sql = cfg.output_buffer.getvalue()
    assert "CREATE TABLE case_runs" in sql and "JSONB" in sql and "BIGSERIAL" in sql
    assert "CREATE UNIQUE INDEX uq_agent_executions_one_active" in sql
    assert "WHERE execution_status IN ('PENDING', 'RUNNING')" in sql
    assert "pw" not in sql


def test_alembic_requires_database_url(monkeypatch):
    monkeypatch.setenv("DATABASE_URL", "")
    cfg = alembic_config()
    cfg.output_buffer = io.StringIO()
    with pytest.raises(DatabaseNotConfiguredError):
        command.upgrade(cfg, "head", sql=True)


def _now():
    from datetime import datetime, timezone
    return datetime.now(timezone.utc)
