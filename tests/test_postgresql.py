"""Behaviour SQLite cannot show: advisory and row locks, snapshots and types.

Needs local Docker; skipped otherwise (see conftest.postgres_server).
"""

import threading
import time
from collections import Counter
from concurrent.futures import ThreadPoolExecutor

import pytest
from alembic.autogenerate import compare_metadata
from alembic.migration import MigrationContext
from sqlalchemy import event, func, select, text
from sqlalchemy.exc import DataError, DBAPIError, IntegrityError

from app.agents.attempts import AttemptResult, finish_attempt
from app.agents.registry import ADVOCATE_IDS, JUDGE_IDS
from app.api import views
from app.db.base import Base
from app.db.models import AuditEvent, CaseRun
from app.db.session import create_session_factory
from app.orchestration import creation
from app.orchestration.creation import (
    DailyLimitReachedError,
    IdempotencyConflictError,
    create_run,
    normalise_charge_sheet,
)
from app.orchestration.lifecycle import lock_run, settle
from app.orchestration.retry import RetryNotEligibleError, accept_retry
from tribunal_fakes import (
    ALL_ADVOCATES,
    MODEL,
    FakeClient,
    FakeJudgeStage,
    events,
    execute_run,
    judge_setup_error,
    latest,
    run_status,
    seed_run,
    statuses,
    transitions,
)

WORKERS = 8


@pytest.fixture
def factory(pg_engine):
    return create_session_factory(pg_engine)


def race(function, arguments):
    """Call the function from one thread per argument at the same moment."""
    barrier = threading.Barrier(len(arguments))

    def call(argument):
        barrier.wait(timeout=20)
        try:
            return function(argument)
        except Exception as exc:
            return exc

    with ThreadPoolExecutor(len(arguments)) as pool:
        return list(pool.map(call, arguments))


def run_count(factory):
    with factory() as s:
        return s.scalar(select(func.count()).select_from(CaseRun))


def create(factory, key=None, limit=3, notes=None):
    return create_run(factory, normalise_charge_sheet({"notes": notes}), idempotency_key=key,
                      daily_limit=limit)


def test_the_migration_matches_the_models(pg_engine):
    with pg_engine.connect() as connection:
        assert compare_metadata(MigrationContext.configure(connection), Base.metadata) == []


def test_concurrent_requests_never_exceed_the_quota(factory):
    results = race(lambda _: create(factory), range(WORKERS))
    assert sum(isinstance(r, DailyLimitReachedError) for r in results) == WORKERS - 3
    assert run_count(factory) == 3


def test_concurrent_requests_with_one_key_create_one_run(factory):
    results = race(lambda _: create(factory, "same"), range(WORKERS))
    assert len({r.run_id for r in results}) == 1
    assert Counter(r.created for r in results) == {True: 1, False: WORKERS - 1}
    assert run_count(factory) == 1


def test_concurrent_requests_with_one_key_and_different_bodies_conflict(factory):
    results = race(lambda n: create(factory, "same", notes=str(n)), range(WORKERS))
    assert sum(isinstance(r, IdempotencyConflictError) for r in results) == WORKERS - 1
    assert run_count(factory) == 1


def test_run_creation_waits_for_the_advisory_lock(factory):
    with ThreadPoolExecutor(1) as pool:
        with factory() as holder, holder.begin():
            creation._lock_run_creation(holder)
            pending = pool.submit(create, factory)
            time.sleep(0.5)
            assert not pending.done() and run_count(factory) == 0
        assert pending.result(timeout=20).created


def test_a_unique_violation_is_resolved_by_repeating_the_lookup(factory, monkeypatch):
    """Without the advisory lock, the unique constraint is the last safeguard."""
    monkeypatch.setattr(creation, "_lock_run_creation", lambda session: None)
    results = race(lambda _: create(factory, "same", limit=100), range(WORKERS))
    assert not [r for r in results if isinstance(r, Exception)]
    assert len({r.run_id for r in results}) == 1 and run_count(factory) == 1


def test_concurrent_retries_of_one_agent_create_one_attempt(factory):
    run_id = seed_run(factory, "INCOMPLETE", {**ALL_ADVOCATES, "ADV-01": ["FAILED"]})
    results = race(
        lambda _: accept_retry(
            factory, run_id, "ADV-01", judge_stage=FakeJudgeStage(), model_id=MODEL),
        range(WORKERS))
    refused = [r for r in results if isinstance(r, RetryNotEligibleError)]
    assert len(refused) == WORKERS - 1 and {r.reason for r in refused} == {"RUN_NOT_RESUMABLE"}
    assert statuses(factory, run_id)["ADV-01"] == (2, "PENDING")


@pytest.mark.parametrize("round_number", range(3))
def test_advocates_finishing_together_settle_exactly_once(factory, round_number):
    run_id = seed_run(factory, "ADVOCATES_RUNNING", {a: ["RUNNING"] for a in ADVOCATE_IDS})
    ids = [latest(factory, run_id)[a].id for a in ADVOCATE_IDS]

    def finish(execution_id):
        with factory() as s, s.begin():
            finish_attempt(s, execution_id, AttemptResult(
                "COMPLETED", raw_output="{}", validated_output={"ok": True}))
            return settle(s, run_id, judge_stage=FakeJudgeStage(), model_id=MODEL)

    results = race(finish, ids)
    assert sorted(len(r) for r in results) == [0, 0, 0, 3]
    assert transitions(factory, run_id) == [("ADVOCATES_RUNNING", "JUDGES_RUNNING")]
    assert {j: statuses(factory, run_id)[j] for j in JUDGE_IDS} == {
        j: (1, "PENDING") for j in JUDGE_IDS}


def unstorable_row(session, execution):
    """PostgreSQL refuses NUL in JSONB (a DataError); SQLite would accept it."""
    execution.input_snapshot = {"system_message": "a\x00b"}
    session.flush()


@pytest.mark.parametrize("failing_judge", JUDGE_IDS)
def test_a_real_data_error_is_not_a_setup_failure(factory, failing_judge):
    stage = FakeJudgeStage(failing_judge, unstorable_row)
    run_id = seed_run(factory, "ADVOCATES_RUNNING", ALL_ADVOCATES)
    with pytest.raises(DataError):
        with factory() as s, s.begin():
            settle(s, run_id, judge_stage=stage, model_id=MODEL)
    assert run_status(factory, run_id) == "ADVOCATES_RUNNING" and events(factory, run_id) == []

    run_id = execute_run(factory, FakeClient(), stage)
    assert not any("reason" in e.event_data for e in events(factory, run_id))
    assert set(statuses(factory, run_id)) == set(ADVOCATE_IDS)


def test_the_savepoint_is_undone_inside_a_transaction_that_still_commits(factory, pg_engine):
    """Checks the statements PostgreSQL actually received."""
    run_id = seed_run(factory, "ADVOCATES_RUNNING", {
        **ALL_ADVOCATES, "ADV-04": ["RUNNING"]})
    execution_id = latest(factory, run_id)["ADV-04"].id
    seen = []
    listeners = {
        "savepoint": lambda conn, name: seen.append("SAVEPOINT"),
        "rollback_savepoint": lambda conn, name, context: seen.append("ROLLBACK TO"),
        "rollback": lambda conn: seen.append("ROLLBACK"),
        "commit": lambda conn: seen.append("COMMIT"),
    }
    for name, listener in listeners.items():
        event.listen(pg_engine, name, listener)
    try:
        with factory() as s, s.begin():
            finish_attempt(s, execution_id, AttemptResult(
                "COMPLETED", raw_output="{}", validated_output={"kept": True}))
            assert settle(s, run_id, judge_stage=FakeJudgeStage("JUD-03", judge_setup_error),
                          model_id=MODEL) == ()
    finally:
        for name, listener in listeners.items():
            event.remove(pg_engine, name, listener)
    assert seen == ["SAVEPOINT", "ROLLBACK TO", "COMMIT"]
    assert latest(factory, run_id)["ADV-04"].validated_output == {"kept": True}
    assert set(statuses(factory, run_id)) == set(ADVOCATE_IDS)


def test_a_lost_connection_is_not_a_setup_failure(factory):
    def lose_connection(session, execution):
        session.execute(text("SELECT pg_terminate_backend(pg_backend_pid())"))

    run_id = execute_run(factory, FakeClient(), FakeJudgeStage("JUD-02", lose_connection))
    assert not any("reason" in e.event_data for e in events(factory, run_id))
    assert set(statuses(factory, run_id)) == set(ADVOCATE_IDS)
    assert run_status(factory, run_id) == "INCOMPLETE"


def test_the_run_lock_blocks_a_second_transaction(factory):
    run_id = seed_run(factory, "INCOMPLETE", {})
    with factory() as first, first.begin():
        lock_run(first, run_id)
        with factory() as second, second.begin():
            second.execute(text("SET LOCAL lock_timeout = '200ms'"))
            with pytest.raises(DBAPIError):
                lock_run(second, run_id)


def test_only_one_active_attempt_per_agent(factory):
    with pytest.raises(IntegrityError):
        seed_run(factory, "ADVOCATES_RUNNING", {"ADV-01": ["PENDING", "PENDING"]})


def test_the_utc_day_does_not_depend_on_the_session_time_zone(factory):
    starts = set()
    for zone in ("UTC", "Pacific/Kiritimati", "Pacific/Pago_Pago"):
        with factory() as s, s.begin():
            s.execute(text(f"SET LOCAL TIME ZONE '{zone}'"))
            starts.add(creation._utc_day_start(s))
    assert len(starts) == 1 and starts.pop().hour == 0


def test_views_read_one_snapshot(factory):
    run_id = seed_run(factory, "INCOMPLETE", {"ADV-01": ["FAILED"]})
    with factory() as reader:
        views._use_one_snapshot(reader)
        reader.get_one(CaseRun, run_id)
        accept_retry(factory, run_id, "ADV-01", judge_stage=FakeJudgeStage(), model_id=MODEL)
        assert [a.execution_status for a in views._load_attempts(reader, run_id)] == ["FAILED"]
    # The isolation level does not stay on the pooled connection.
    with factory() as s:
        assert s.scalar(text("SHOW transaction_isolation")) == "read committed"
    assert run_status(factory, run_id) == "ADVOCATES_RUNNING"


@pytest.mark.parametrize("value", ["a\x00b", "a\ud800b"])
def test_text_rejected_by_validation_is_text_postgresql_cannot_store(factory, value):
    assert not creation.is_storable_text(value)
    with pytest.raises((DBAPIError, UnicodeEncodeError)):
        with factory.begin() as s:
            s.add(CaseRun(case_id="TRB-JS-001", request_hash="h",
                          charge_sheet_snapshot={"notes": value}))
    assert run_count(factory) == 0
    with factory() as s:
        assert s.scalar(select(func.count()).select_from(AuditEvent)) == 0
