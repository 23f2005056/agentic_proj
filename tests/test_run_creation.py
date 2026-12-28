"""Charge-sheet validation, idempotency and the daily quota."""

from datetime import datetime, timedelta, timezone

import pytest
from sqlalchemy import func, select, update

from app.agents.canonical import CANONICAL_CHARGE_SHEET
from app.db.models import AuditEvent, CaseRun
from app.db.session import create_session_factory
from app.orchestration.creation import (
    DailyLimitReachedError,
    IdempotencyConflictError,
    RunAlreadyActiveError,
    charge_sheet_issues,
    compute_request_hash,
    create_run,
    is_valid_idempotency_key,
    normalise_charge_sheet,
)

SHEET = dict(CANONICAL_CHARGE_SHEET)


@pytest.fixture
def factory(any_engine):
    return create_session_factory(any_engine)


def create(factory, key=None, limit=3, **extra):
    return create_run(
        factory, normalise_charge_sheet({**SHEET, **extra}), idempotency_key=key,
        daily_limit=limit)


def finish(factory, status="FAILED"):
    with factory.begin() as s:
        done = datetime.now(timezone.utc) if status == "COMPLETED" else None
        s.execute(update(CaseRun).values(run_status=status, completed_at=done))


def count(factory, model=CaseRun):
    with factory() as s:
        return s.scalar(select(func.count()).select_from(model))


@pytest.mark.parametrize("notes", [{}, {"notes": None}, {"notes": ""}, {"notes": "é" * 2000}])
def test_canonical_sheets_are_accepted(notes):
    assert charge_sheet_issues({**SHEET, **notes}) == []


@pytest.mark.parametrize("field", list(SHEET))
@pytest.mark.parametrize("change", ["missing", "space", "case", "empty", "number", "null"])
def test_every_canonical_field_must_match_exactly(field, change):
    sheet = dict(SHEET)
    if change == "missing":
        del sheet[field]
    else:
        sheet[field] = {"space": SHEET[field] + " ", "case": SHEET[field].swapcase(),
                        "empty": "", "number": 1, "null": None}[change]
    assert [i["field"] for i in charge_sheet_issues(sheet)] == [field]


@pytest.mark.parametrize("notes", ["x" * 2001, 5, [], "a\x00b", "a\ud800b", "\udfff"])
def test_unacceptable_notes(notes):
    issues = charge_sheet_issues({**SHEET, "notes": notes})
    assert [i["field"] for i in issues] == ["notes"]


@pytest.mark.parametrize("payload", [None, [], "x", 1, {**SHEET, "PRIVATE": 1}])
def test_other_bodies_are_rejected_without_echoing_them(payload):
    issues = charge_sheet_issues(payload)
    assert [i["field"] for i in issues] == ["body"] and "PRIVATE" not in str(issues)


@pytest.mark.parametrize(("key", "valid"), [
    ("a", True), ("~ !", True), ("k" * 255, True), ("k" * 256, False), ("", False),
    ("a\n", False), ("é", False), ("a\tb", False)])
def test_idempotency_key_format(key, valid):
    assert is_valid_idempotency_key(key) is valid


def test_missing_and_null_notes_hash_alike_and_empty_differs():
    def digest(extra):
        return compute_request_hash(normalise_charge_sheet({**SHEET, **extra}))
    assert digest({}) == digest({"notes": None})
    assert len({digest({}), digest({"notes": ""}), digest({"notes": "x"})}) == 3


def test_a_created_run_is_durable_and_audited(factory):
    notes = "  verbatim é 😀 \n"
    run = create(factory, "k", notes=notes)
    assert (run.run_status, run.created) == ("CREATED", True)
    with factory() as s:
        row = s.get_one(CaseRun, run.run_id)
        assert row.charge_sheet_snapshot == {**SHEET, "notes": notes}
        event = s.scalars(select(AuditEvent)).one()
        assert (event.event_type, event.event_data) == (
            "RUN_CREATED", {"case_id": "TRB-JS-001", "tribunal_version": 1})


def test_replay_returns_the_current_state_even_when_the_quota_is_used(factory):
    first = create(factory, "k", limit=1)
    with factory.begin() as s:
        s.execute(update(CaseRun).values(run_status="FAILED"))
    replay = create(factory, "k", limit=1, notes=None)
    assert (replay.run_id, replay.run_status, replay.created) == (first.run_id, "FAILED", False)
    with pytest.raises(IdempotencyConflictError):
        create(factory, "k", limit=1, notes="")
    assert count(factory) == count(factory, AuditEvent) == 1


def test_quota_counts_todays_runs_whatever_became_of_them(factory):
    run = create(factory, limit=2)
    finish(factory)
    create(factory, limit=2)
    finish(factory, "COMPLETED")
    with pytest.raises(DailyLimitReachedError) as error:
        create(factory, "unused", limit=2)
    midnight = error.value.reset_at
    now = datetime.now(timezone.utc)
    assert now < midnight <= now + timedelta(days=1)
    assert (midnight.hour, midnight.minute, midnight.second, midnight.microsecond) == (0, 0, 0, 0)
    assert midnight.utcoffset() == timedelta(0) and error.value.limit == 2
    assert count(factory) == 2

    # A run from yesterday does not count, and the refused key is still unused.
    with factory.begin() as s:
        s.execute(update(CaseRun).where(CaseRun.id == run.run_id)
                  .values(created_at=midnight - timedelta(days=1, seconds=1)))
    assert create(factory, "unused", limit=2).created


@pytest.mark.parametrize("status", ["CREATED", "ADVOCATES_RUNNING", "JUDGES_RUNNING"])
def test_an_active_run_refuses_another_but_not_its_own_replay(factory, status):
    first = create(factory, "k", limit=1)
    finish(factory, status)
    for key in (None, "other"):
        with pytest.raises(RunAlreadyActiveError) as error:  # not the used quota
            create(factory, key, limit=1)
        assert (error.value.run_id, error.value.run_status) == (first.run_id, status)
    replay = create(factory, "k", limit=1)
    assert (replay.run_id, replay.run_status, replay.created) == (first.run_id, status, False)
    with pytest.raises(IdempotencyConflictError):
        create(factory, "k", limit=1, notes="changed")
    assert count(factory) == count(factory, AuditEvent) == 1


@pytest.mark.parametrize("status", ["COMPLETED", "FAILED", "INCOMPLETE", "INTERRUPTED"])
def test_a_settled_run_does_not_block_a_new_one(factory, status):
    create(factory, "k")
    finish(factory, status)
    assert create(factory, "other").created
