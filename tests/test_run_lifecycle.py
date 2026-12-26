"""Transitions, settlement, dispatch, retries and reconciliation on both databases."""

import asyncio
import json
import uuid

import pytest
from sqlalchemy.exc import DataError, IntegrityError, OperationalError

from app.agents.attempts import add_attempt, create_first_attempt
from app.agents.registry import ADVOCATE_IDS, AGENT_ROLE, ALL_AGENTS, JUDGE_IDS
from app.api.views import run_view
from app.db.models import AGENT_IDS, RUN_STATUSES, AgentExecution, CaseRun
from app.db.session import create_session_factory
from app.orchestration import orchestrator as orchestrator_module
from app.orchestration.judge_stage import JudgeSetupError
from app.orchestration.lifecycle import (
    TRANSITIONS,
    RunStateError,
    change_status,
    create_judge_attempt,
    lock_run,
    retry_refusal,
    settle,
)
from app.orchestration.orchestrator import (
    MAX_CONCURRENT_EXECUTIONS,
    DispatchError,
    Orchestrator,
)
from app.orchestration.reconcile import reconcile_interrupted_runs
from app.orchestration.retry import (
    RetryNotEligibleError,
    RetryTargetNotFoundError,
    accept_retry,
)
from tribunal_fakes import (
    ALL_ADVOCATES,
    ALL_JUDGES,
    MODEL,
    FakeClient,
    FakeJudgeStage,
    advocate_output,
    events,
    execute_run,
    latest,
    new_run,
    orchestrating,
    run_status,
    seed_run,
    statuses,
    transitions,
)

DONE = (1, "COMPLETED")


@pytest.fixture
def factory(any_engine):
    return create_session_factory(any_engine)


@pytest.fixture(autouse=True)
def fast_backoff(monkeypatch):
    monkeypatch.setattr(orchestrator_module, "RECORD_BACKOFF_SECONDS", (0.01, 0.01))


def retry(factory, run_id, agent_id, stage=None):
    return accept_retry(
        factory, run_id, agent_id, judge_stage=stage or FakeJudgeStage(), model_id=MODEL
    )


def retry_and_run(factory, run_id, agent_id, client, stage=None):
    accepted = retry(factory, run_id, agent_id, stage)

    async def scenario():
        async with orchestrating(factory, client, stage) as orchestrator:
            await orchestrator.dispatch_attempt(accepted.execution_id, agent_id)
            await orchestrator.wait_idle()

    asyncio.run(scenario())
    return accepted


async def until(condition):
    async with asyncio.timeout(20):
        while not condition():
            await asyncio.sleep(0.01)


# ---- registry and transitions ----


def test_registry_lists_the_seven_agents_in_database_order():
    assert tuple(a.agent_id for a in ALL_AGENTS) == AGENT_IDS
    assert [AGENT_ROLE[j] for j in JUDGE_IDS] == ["judge"] * 3


@pytest.mark.parametrize("before", RUN_STATUSES)
@pytest.mark.parametrize("after", RUN_STATUSES)
def test_only_documented_transitions_are_possible(session, before, after):
    factory = create_session_factory(session.get_bind())
    run_id = seed_run(factory, before, {})
    with factory() as s, s.begin():
        run = lock_run(s, run_id)
        if after in TRANSITIONS[before]:
            change_status(s, run, after)
            assert (run.completed_at is not None) == (after == "COMPLETED")
        else:
            with pytest.raises(RunStateError):
                change_status(s, run, after)
    assert transitions(factory, run_id) == (
        [(before, after)] if after in TRANSITIONS[before] else []
    )


# ---- settlement ----


@pytest.mark.parametrize(
    ("before", "attempts", "after"),
    [
        ("ADVOCATES_RUNNING", ALL_ADVOCATES, "JUDGES_RUNNING"),
        ("ADVOCATES_RUNNING", {**ALL_ADVOCATES, "ADV-02": ["FAILED", "COMPLETED"]},
         "JUDGES_RUNNING"),
        ("ADVOCATES_RUNNING", {**ALL_ADVOCATES, "ADV-02": ["FAILED"]}, "INCOMPLETE"),
        ("ADVOCATES_RUNNING", {**ALL_ADVOCATES, "ADV-02": ["TIMED_OUT"]}, "INCOMPLETE"),
        ("ADVOCATES_RUNNING", {**ALL_ADVOCATES, "ADV-02": ["INVALID_OUTPUT"]}, "INCOMPLETE"),
        ("ADVOCATES_RUNNING", {"ADV-01": ["COMPLETED"]}, "INCOMPLETE"),
        ("ADVOCATES_RUNNING", {**ALL_ADVOCATES, "ADV-02": ["PENDING"]}, "ADVOCATES_RUNNING"),
        ("ADVOCATES_RUNNING", {"ADV-01": ["FAILED"], "ADV-02": ["RUNNING"]},
         "ADVOCATES_RUNNING"),
        ("JUDGES_RUNNING", {**ALL_ADVOCATES, **ALL_JUDGES}, "COMPLETED"),
        ("JUDGES_RUNNING", {**ALL_ADVOCATES, **ALL_JUDGES, "JUD-03": ["FAILED"]}, "INCOMPLETE"),
        ("JUDGES_RUNNING", {**ALL_ADVOCATES, "JUD-01": ["COMPLETED"]}, "INCOMPLETE"),
        ("JUDGES_RUNNING", {**ALL_ADVOCATES, **ALL_JUDGES, "JUD-03": ["RUNNING"]},
         "JUDGES_RUNNING"),
        ("INTERRUPTED", ALL_ADVOCATES, "INTERRUPTED"),
        ("INCOMPLETE", ALL_ADVOCATES, "INCOMPLETE"),
    ],
)
def test_settlement(factory, before, attempts, after):
    run_id = seed_run(factory, before, attempts)
    with factory() as s, s.begin():
        created = settle(s, run_id, judge_stage=FakeJudgeStage(), model_id=MODEL)
    assert run_status(factory, run_id) == after
    judges_started = before == "ADVOCATES_RUNNING" and after == "JUDGES_RUNNING"
    assert len(created) == (3 if judges_started else 0)
    if judges_started:
        assert {k: v for k, v in statuses(factory, run_id).items() if k in JUDGE_IDS} == {
            j: (1, "PENDING") for j in JUDGE_IDS}


@pytest.mark.parametrize("state", ["PENDING", "RUNNING", "FAILED", "TIMED_OUT", None])
def test_a_judge_attempt_requires_four_completed_advocates(factory, state):
    attempts = {**ALL_ADVOCATES, "ADV-04": [state]} if state else {"ADV-01": ["COMPLETED"]}
    run_id = seed_run(factory, "INCOMPLETE", attempts)
    stage = FakeJudgeStage()
    with factory() as s, pytest.raises(RunStateError):
        create_judge_attempt(
            s, run_id, "JUD-01", latest(factory, run_id), judge_stage=stage, model_id=MODEL)
    assert stage.arguments == {}


# ---- complete runs ----


def test_a_successful_run_completes_with_ordered_audit_events(factory):
    client = FakeClient()
    run_id = execute_run(factory, client)
    assert statuses(factory, run_id) == {a: DONE for a in AGENT_IDS}
    assert sorted(client.calls) == sorted(AGENT_IDS)
    assert set(client.calls[:4]) == set(ADVOCATE_IDS)
    assert transitions(factory, run_id) == [
        ("CREATED", "ADVOCATES_RUNNING"), ("ADVOCATES_RUNNING", "JUDGES_RUNNING"),
        ("JUDGES_RUNNING", "COMPLETED")]

    trail = events(factory, run_id)
    names = [e.event_type for e in trail]
    assert names[:2] == ["RUN_CREATED", "RUN_STATUS_CHANGED"]
    assert names[-2:] == ["EXECUTION_COMPLETED", "RUN_STATUS_CHANGED"]
    # The stage change directly follows the last advocate's terminal event.
    to_judges = next(i for i, e in enumerate(trail) if e.event_data.get("to") == "JUDGES_RUNNING")
    assert names[to_judges - 1] == "EXECUTION_COMPLETED"
    assert not any(e.event_data.get("agent_id") in JUDGE_IDS for e in trail[:to_judges])
    assert not any(e.event_data.get("agent_id") in ADVOCATE_IDS for e in trail[to_judges:])
    for agent_id in ADVOCATE_IDS:
        assert [e.event_type for e in trail if e.event_data.get("agent_id") == agent_id] == [
            "EXECUTION_STARTED", "VALIDATION_PASSED", "EXECUTION_COMPLETED"]


def test_judges_receive_equal_but_unshared_arguments(factory):
    stage = FakeJudgeStage()
    execute_run(factory, FakeClient(), stage)
    a, b, c = (stage.arguments[j] for j in JUDGE_IDS)
    assert a == b == c
    assert a[0].validated_output is not b[0].validated_output
    assert "Position of" not in repr(a)


def test_advocate_inputs_contain_no_other_advocates_output(factory):
    client = FakeClient()
    execute_run(factory, client)
    for agent_id, system, user in client.inputs:
        if agent_id in ADVOCATE_IDS:
            assert "Position of" not in system + user


@pytest.mark.parametrize(
    ("outcome", "status", "code"),
    [("error", "FAILED", "PROVIDER_ERROR"), ("timeout", "TIMED_OUT", "TIMEOUT"),
     ("invalid", "INVALID_OUTPUT", "SCHEMA_VALIDATION_FAILED"),
     ("crash", "FAILED", "INTERNAL_ERROR")],
)
def test_one_failing_advocate_does_not_stop_the_others(factory, outcome, status, code):
    client = FakeClient({"ADV-02": [outcome]})
    run_id = execute_run(factory, client)
    assert statuses(factory, run_id) == {
        **{a: DONE for a in ADVOCATE_IDS}, "ADV-02": (1, status)}
    assert latest(factory, run_id)["ADV-02"].error_code == code
    assert run_status(factory, run_id) == "INCOMPLETE"
    assert sorted(client.calls) == sorted(ADVOCATE_IDS)  # one call each: no automatic retry


def test_a_failing_judge_keeps_the_other_verdicts(factory):
    run_id = execute_run(factory, FakeClient({"JUD-02": ["error"]}))
    assert run_status(factory, run_id) == "INCOMPLETE"
    assert statuses(factory, run_id) == {**{a: DONE for a in AGENT_IDS}, "JUD-02": (1, "FAILED")}


# ---- bounded concurrency ----


def test_executions_share_one_limit_and_wait_as_pending_without_a_session(factory):
    # Seeded: the application itself refuses a second active run.
    first, second = new_run(factory), seed_run(factory, "CREATED", {})
    pool = factory.kw["bind"].pool

    async def scenario():
        client = FakeClient(gate=asyncio.Event())
        async with orchestrating(factory, client) as orchestrator:
            await orchestrator.dispatch_run(first)
            await orchestrator.dispatch_run(second)
            await until(lambda: client.active == MAX_CONCURRENT_EXECUTIONS
                        and len(latest(factory, first)) == len(latest(factory, second)) == 4)
            await until(lambda: pool.checkedout() == 0)
            await asyncio.sleep(0.2)
            assert (client.active, pool.checkedout()) == (4, 0)
            states = [s for r in (first, second) for _, s in statuses(factory, r).values()]
            assert sorted(states) == ["PENDING"] * 4 + ["RUNNING"] * 4
            waiting = [a for r in (first, second) for a in latest(factory, r).values()
                       if a.execution_status == "PENDING"]
            assert all(a.started_at is None for a in waiting)
            client.gate.set()
            await orchestrator.wait_idle()
        return client

    client = asyncio.run(scenario())
    assert MAX_CONCURRENT_EXECUTIONS == 4
    assert client.peak == 4  # across two runs, advocates and judges
    assert len(client.calls) == 14
    assert run_status(factory, first) == run_status(factory, second) == "COMPLETED"


def test_a_limit_of_one_runs_every_agent_alone_and_in_order(factory):
    run_id = new_run(factory)

    async def scenario():
        client = FakeClient(gate=asyncio.Event())
        orchestrator = Orchestrator(
            factory, client, judge_stage=FakeJudgeStage(), model_id=MODEL, max_concurrent=1)
        try:
            await orchestrator.dispatch_run(run_id)
            await until(lambda: client.active == 1)
            await asyncio.sleep(0.2)
            states = statuses(factory, run_id)
            assert [states[a][1] for a in ADVOCATE_IDS] == ["RUNNING"] + ["PENDING"] * 3
            client.gate.set()
            await orchestrator.wait_idle()
        finally:
            await orchestrator.shutdown()
        return client

    client = asyncio.run(scenario())
    assert client.peak == 1 and client.calls == list(ADVOCATE_IDS + JUDGE_IDS)
    assert run_status(factory, run_id) == "COMPLETED"


@pytest.mark.parametrize("limit", [0, -1])
def test_a_limit_that_would_start_nothing_is_refused(factory, limit):
    with pytest.raises(ValueError):
        Orchestrator(factory, FakeClient(), judge_stage=FakeJudgeStage(), model_id=MODEL,
                     max_concurrent=limit)


# ---- dispatch and recording failures ----


def failing_spawn(orchestrator, monkeypatch, should_fail):
    original, count = orchestrator._spawn, iter(range(100))

    def spawn(coroutine):
        if should_fail(next(count)):
            coroutine.close()
            raise RuntimeError("no task")
        original(coroutine)

    monkeypatch.setattr(orchestrator, "_spawn", spawn)


def test_a_run_that_cannot_be_scheduled_fails(factory, monkeypatch):
    run_id = new_run(factory)

    async def scenario():
        async with orchestrating(factory, FakeClient()) as orchestrator:
            failing_spawn(orchestrator, monkeypatch, lambda n: True)
            with pytest.raises(DispatchError) as error:
                await orchestrator.dispatch_run(run_id)
            assert error.value.run_status == "FAILED"

    asyncio.run(scenario())
    assert events(factory, run_id)[-1].event_data == {
        "from": "CREATED", "to": "FAILED", "reason": "DISPATCH_FAILED"}
    assert statuses(factory, run_id) == {}


def test_a_setup_failure_is_a_run_level_reason_only(factory, monkeypatch):
    def broken(session, run_id, agent_id, *, model_id):
        if agent_id == "ADV-03":
            raise RuntimeError("PRIVATE-DETAIL")
        return create_first_attempt(session, run_id, agent_id, model_id=model_id)

    monkeypatch.setattr(orchestrator_module, "create_first_attempt", broken)
    client = FakeClient()
    run_id = execute_run(factory, client)
    assert run_status(factory, run_id) == "FAILED"
    assert statuses(factory, run_id) == {} and client.calls == []
    assert events(factory, run_id)[-1].event_data == {
        "from": "CREATED", "to": "FAILED", "reason": "SETUP_FAILED"}


def test_one_undispatched_advocate_fails_and_the_rest_continue(factory, monkeypatch):
    run_id = new_run(factory)
    client = FakeClient()

    async def scenario():
        async with orchestrating(factory, client) as orchestrator:
            failing_spawn(orchestrator, monkeypatch, lambda n: n == 2)  # 0 is the run itself
            await orchestrator.dispatch_run(run_id)
            await orchestrator.wait_idle()

    asyncio.run(scenario())
    attempt = latest(factory, run_id)["ADV-02"]
    assert (attempt.execution_status, attempt.error_code, attempt.safe_error_message) == (
        "FAILED", "INTERNAL_ERROR", "Execution could not be dispatched.")
    assert attempt.completed_at is not None and attempt.started_at is None
    assert sorted(client.calls) == ["ADV-01", "ADV-03", "ADV-04"]
    assert run_status(factory, run_id) == "INCOMPLETE"


def test_an_undispatched_retry_fails_settles_and_uses_the_attempt(factory, monkeypatch):
    run_id = seed_run(factory, "INCOMPLETE", {**ALL_ADVOCATES, "ADV-01": ["FAILED"]})
    accepted = retry(factory, run_id, "ADV-01")

    async def scenario():
        async with orchestrating(factory, FakeClient()) as orchestrator:
            failing_spawn(orchestrator, monkeypatch, lambda n: True)
            with pytest.raises(DispatchError) as error:
                await orchestrator.dispatch_attempt(accepted.execution_id, "ADV-01")
            assert error.value.run_status == "INCOMPLETE"

    asyncio.run(scenario())
    assert statuses(factory, run_id)["ADV-01"] == (2, "FAILED")
    with pytest.raises(RetryNotEligibleError, match="ATTEMPT_LIMIT_REACHED"):
        retry(factory, run_id, "ADV-01")


def test_a_failure_record_is_repeated_but_the_provider_call_is_not(factory, monkeypatch):
    """For one attempt, the terminal write fails twice, then the failure record once."""
    run_id = new_run(factory)
    client = FakeClient()
    real = orchestrator_module.settle
    calls = {}  # settlements per attempt; the first attempt seen is the unlucky one

    def flaky(session, settled_run, **kw):
        # Settlement has loaded nothing yet, so this is the attempt being ended.
        (ended,) = [o.id for o in session.identity_map.values() if isinstance(o, AgentExecution)]
        calls[ended] = calls.get(ended, 0) + 1
        if ended == next(iter(calls)) and calls[ended] <= 3:
            raise RuntimeError("database unavailable")
        return real(session, settled_run, **kw)

    monkeypatch.setattr(orchestrator_module, "settle", flaky)

    async def scenario():
        async with orchestrating(factory, client) as orchestrator:
            await orchestrator.dispatch_run(run_id)
            await orchestrator.wait_idle()

    asyncio.run(scenario())
    assert list(calls.values()) == [4, 1, 1, 1]
    assert sorted(client.calls) == sorted(ADVOCATE_IDS)
    failed = [r for r in latest(factory, run_id).values() if r.execution_status != "COMPLETED"]
    assert [(r.id, r.execution_status, r.error_code) for r in failed] == [
        (next(iter(calls)), "FAILED", "INTERNAL_ERROR")]
    assert run_status(factory, run_id) == "INCOMPLETE"


@pytest.mark.parametrize("failing_judge", JUDGE_IDS)
def test_a_judge_setup_failure_keeps_every_advocate(factory, failing_judge, caplog):
    stage = FakeJudgeStage(failing_judge)
    client = FakeClient()
    run_id = execute_run(factory, client, stage)

    rows = latest(factory, run_id)
    assert statuses(factory, run_id) == {a: DONE for a in ADVOCATE_IDS}  # and no judge row
    assert all(rows[a].validated_output == advocate_output(a) for a in ADVOCATE_IDS)
    assert all(rows[a].raw_output and rows[a].output_hash for a in ADVOCATE_IDS)
    assert not any(rows[a].error_code for a in ADVOCATE_IDS)
    assert run_status(factory, run_id) == "INCOMPLETE"

    trail = events(factory, run_id)
    for agent_id in ADVOCATE_IDS:
        assert [e.event_type for e in trail if e.event_data.get("agent_id") == agent_id] == [
            "EXECUTION_STARTED", "VALIDATION_PASSED", "EXECUTION_COMPLETED"]
    assert trail[-2].event_type == "EXECUTION_COMPLETED"
    assert (trail[-1].event_type, trail[-1].event_data) == ("RUN_STATUS_CHANGED", {
        "from": "ADVOCATES_RUNNING", "to": "INCOMPLETE", "reason": "SETUP_FAILED"})
    assert "PRIVATE-SETUP-DETAIL" not in caplog.text + str([e.event_data for e in trail])
    assert sorted(client.calls) == sorted(ADVOCATE_IDS)  # nothing repeated or started
    assert reconcile_interrupted_runs(factory) == 0

    # The existing START rule recovers the run once the judges can be set up.
    with factory() as s:
        assert run_view(s, run_id)["run"]["retryable_agent_ids"] == list(JUDGE_IDS)
    stage.fail_for = None
    for judge_id in JUDGE_IDS:
        accepted = retry_and_run(factory, run_id, judge_id, FakeClient(), stage)
        assert (accepted.kind, accepted.attempt_number) == ("START", 1)
    assert run_status(factory, run_id) == "COMPLETED"


def test_a_judge_setup_failure_after_an_advocate_retry_keeps_the_retry(factory):
    run_id = execute_run(factory, FakeClient({"ADV-02": ["error"]}))
    retry_and_run(factory, run_id, "ADV-02", FakeClient(), FakeJudgeStage("JUD-02"))
    assert statuses(factory, run_id) == {
        **{a: DONE for a in ADVOCATE_IDS}, "ADV-02": (2, "COMPLETED")}
    assert events(factory, run_id)[-1].event_data["reason"] == "SETUP_FAILED"


def test_starting_a_judge_that_still_cannot_be_set_up_changes_nothing(factory):
    run_id = seed_run(factory, "INCOMPLETE", ALL_ADVOCATES)
    with pytest.raises(JudgeSetupError):
        retry(factory, run_id, "JUD-01", FakeJudgeStage("JUD-01"))
    assert run_status(factory, run_id) == "INCOMPLETE" and events(factory, run_id) == []
    assert set(statuses(factory, run_id)) == set(ADVOCATE_IDS)


def duplicate_attempt(session, execution):
    """A real unique violation: the same attempt again."""
    add_attempt(session, execution.run_id, execution.agent_id, 1, execution.input_snapshot)


def invalid_status(session, execution):
    """A real check violation."""
    execution.execution_status = "NOT-A-STATUS"
    session.flush()


def raising(error):
    def defect(session, execution):
        raise error
    return defect


UNEXPECTED = [
    pytest.param(duplicate_attempt, IntegrityError, id="unique"),
    pytest.param(invalid_status, IntegrityError, id="check"),
    pytest.param(raising(DataError("x", {}, Exception())), DataError, id="data"),
    pytest.param(raising(OperationalError("x", {}, Exception())), OperationalError,
                 id="operational"),
    pytest.param(raising(KeyError("bug")), KeyError, id="defect"),
]


@pytest.mark.parametrize(("failure", "error"), UNEXPECTED)
def test_settlement_propagates_an_unexpected_error(factory, failure, error):
    run_id = seed_run(factory, "ADVOCATES_RUNNING", ALL_ADVOCATES)
    with pytest.raises(error):
        with factory() as s, s.begin():
            s.get_one(CaseRun, run_id).request_hash = "changed in the same transaction"
            settle(s, run_id, judge_stage=FakeJudgeStage("JUD-02", failure), model_id=MODEL)
    assert run_status(factory, run_id) == "ADVOCATES_RUNNING" and events(factory, run_id) == []
    assert set(statuses(factory, run_id)) == set(ADVOCATE_IDS)
    with factory() as s:  # the whole transaction was undone, not only the savepoint
        assert s.get_one(CaseRun, run_id).request_hash == "h"


@pytest.mark.parametrize(("failure", "_error"), UNEXPECTED)
def test_an_unexpected_error_is_not_recorded_as_a_setup_failure(factory, failure, _error):
    """The run follows API_CONTRACT.md §8.3: the attempt ends as INTERNAL_ERROR."""
    run_id = execute_run(factory, FakeClient(), FakeJudgeStage("JUD-02", failure))
    assert not any("reason" in e.event_data for e in events(factory, run_id))
    rows = latest(factory, run_id)
    assert set(rows) == set(ADVOCATE_IDS)
    assert [r.error_code for r in rows.values() if r.execution_status == "FAILED"] == [
        "INTERNAL_ERROR"]
    assert run_status(factory, run_id) == "INCOMPLETE"


def test_shutdown_leaves_unfinished_work_to_reconciliation(factory):
    run_id = new_run(factory)
    client = FakeClient()

    async def scenario():
        client.gate = asyncio.Event()
        async with orchestrating(factory, client) as orchestrator:
            await orchestrator.dispatch_run(run_id)
            await until(lambda: client.active == 4)

    asyncio.run(scenario())
    assert {s for _, s in statuses(factory, run_id).values()} == {"RUNNING"}
    assert reconcile_interrupted_runs(factory) == 1
    assert run_status(factory, run_id) == "INTERRUPTED"
    assert len(client.calls) == 4  # nothing replayed


# ---- retries ----


@pytest.mark.parametrize(
    ("status", "agent_id", "attempts", "reason"),
    [
        *[(s, "ADV-01", {"ADV-01": ["FAILED"]}, "RUN_NOT_RESUMABLE")
          for s in ("CREATED", "ADVOCATES_RUNNING", "JUDGES_RUNNING", "COMPLETED", "FAILED")],
        ("INCOMPLETE", "ADV-01", {"ADV-01": ["PENDING"]}, "EXECUTION_IN_PROGRESS"),
        ("INCOMPLETE", "ADV-01", {"ADV-01": ["FAILED", "RUNNING"]}, "EXECUTION_IN_PROGRESS"),
        ("INCOMPLETE", "ADV-01", {"ADV-01": ["COMPLETED"]}, "NOT_RETRYABLE_STATUS"),
        ("INCOMPLETE", "ADV-01", {"ADV-01": ["FAILED", "COMPLETED"]}, "NOT_RETRYABLE_STATUS"),
        ("INCOMPLETE", "ADV-01", {"ADV-01": ["FAILED", "TIMED_OUT"]}, "ATTEMPT_LIMIT_REACHED"),
        ("INCOMPLETE", "JUD-01", {**ALL_ADVOCATES, "ADV-01": ["FAILED"]},
         "ADVOCATES_NOT_COMPLETED"),
        ("INTERRUPTED", "JUD-01", {}, "ADVOCATES_NOT_COMPLETED"),
        ("INCOMPLETE", "ADV-01", {"ADV-01": ["FAILED"], "JUD-01": ["FAILED"]}, "ADVOCATE_LOCKED"),
        *[(s, "ADV-01", {"ADV-01": [a]}, None) for s in ("INCOMPLETE", "INTERRUPTED")
          for a in ("FAILED", "TIMED_OUT", "INVALID_OUTPUT")],
        ("INTERRUPTED", "ADV-01", {}, None),
        ("INTERRUPTED", "JUD-01", ALL_ADVOCATES, None),
        ("INCOMPLETE", "JUD-01", {**ALL_ADVOCATES, "JUD-01": ["TIMED_OUT"]}, None),
    ],
)
def test_retry_eligibility(engine, status, agent_id, attempts, reason):
    factory = create_session_factory(engine)
    run_id = seed_run(factory, status, attempts)
    before = statuses(factory, run_id)
    assert retry_refusal(status, agent_id, latest(factory, run_id)) == reason
    if reason is None:
        accepted = retry(factory, run_id, agent_id)
        assert accepted.attempt_number == len(attempts.get(agent_id, [])) + 1
    else:
        with pytest.raises(RetryNotEligibleError, match=reason):
            retry(factory, run_id, agent_id)
        assert statuses(factory, run_id) == before and events(factory, run_id) == []


def test_unknown_retry_targets(engine):
    factory = create_session_factory(engine)
    run_id = seed_run(factory, "COMPLETED", {})
    for run, agent in ((run_id, "ADV-99"), (uuid.uuid4(), "ADV-01")):
        with pytest.raises(RetryTargetNotFoundError):
            retry(factory, run, agent)


def test_a_successful_advocate_retry_resumes_the_run_to_completion(factory):
    run_id = execute_run(factory, FakeClient({"ADV-02": ["error"]}))
    first = latest(factory, run_id)["ADV-02"]
    mark = len(events(factory, run_id))
    client = FakeClient()
    accepted = retry_and_run(factory, run_id, "ADV-02", client)

    assert (accepted.kind, accepted.attempt_number, accepted.run_status) == (
        "RETRY", 2, "ADVOCATES_RUNNING")
    assert sorted(client.calls) == ["ADV-02", *JUDGE_IDS]  # completed agents never re-run
    assert run_status(factory, run_id) == "COMPLETED"
    second = latest(factory, run_id)["ADV-02"]
    assert second.input_snapshot == first.input_snapshot
    with factory() as s:
        kept = s.get_one(AgentExecution, first.id)
        assert (kept.execution_status, kept.error_code) == ("FAILED", "PROVIDER_ERROR")

    trail = events(factory, run_id)[mark:]
    assert [e.event_type for e in trail[:4]] == [
        "RETRY_REQUESTED", "RETRY_RECORDED", "RUN_STATUS_CHANGED", "EXECUTION_STARTED"]
    details = {"agent_id": "ADV-02", "attempt_number": 2, "kind": "RETRY"}
    assert (trail[0].execution_id, trail[0].event_data) == (None, details)
    assert (trail[1].execution_id, trail[1].event_data) == (second.id, details)


def test_a_judge_retry_runs_only_that_judge(factory):
    run_id = execute_run(factory, FakeClient({"JUD-01": ["error"], "JUD-02": ["timeout"]}))
    client = FakeClient()
    assert retry_and_run(factory, run_id, "JUD-01", client).run_status == "JUDGES_RUNNING"
    assert client.calls == ["JUD-01"]
    assert run_status(factory, run_id) == "INCOMPLETE"
    retry_and_run(factory, run_id, "JUD-02", FakeClient())
    assert run_status(factory, run_id) == "COMPLETED"


# ---- reconciliation ----


@pytest.mark.parametrize(
    ("status", "attempts", "corrected"),
    [
        ("CREATED", {}, []),
        ("ADVOCATES_RUNNING",
         {"ADV-01": ["COMPLETED"], "ADV-02": ["PENDING"], "ADV-03": ["RUNNING"],
          "ADV-04": ["FAILED", "RUNNING"]}, ["ADV-02", "ADV-03", "ADV-04"]),
        ("ADVOCATES_RUNNING", ALL_ADVOCATES, []),
        ("JUDGES_RUNNING", {**ALL_ADVOCATES, "JUD-01": ["COMPLETED"], "JUD-02": ["RUNNING"],
                            "JUD-03": ["PENDING"]}, ["JUD-02", "JUD-03"]),
        ("JUDGES_RUNNING", {**ALL_ADVOCATES, **ALL_JUDGES}, []),
    ],
)
def test_reconciliation_interrupts_unfinished_runs_once(factory, status, attempts, corrected):
    run_id = seed_run(factory, status, attempts)
    before = latest(factory, run_id)
    assert reconcile_interrupted_runs(factory) == 1

    after = latest(factory, run_id)
    assert run_status(factory, run_id) == "INTERRUPTED"
    for agent_id, attempt in after.items():
        if agent_id in corrected:
            assert (attempt.execution_status, attempt.error_code, attempt.safe_error_message) == (
                "FAILED", "PROCESS_INTERRUPTED", "Execution interrupted by backend restart.")
            assert attempt.completed_at is not None
            assert attempt.input_snapshot == before[agent_id].input_snapshot
        else:
            assert (attempt.execution_status, attempt.validated_output, attempt.completed_at) == (
                before[agent_id].execution_status, before[agent_id].validated_output,
                before[agent_id].completed_at)

    trail = events(factory, run_id)
    assert [e.event_type for e in trail] == (
        ["RECONCILIATION_APPLIED"] * (len(corrected) + 1) + ["RUN_STATUS_CHANGED"])
    assert [e.event_data for e in trail[:-2]] == [
        {"agent_id": a, "attempt_number": before[a].attempt_number,
         "previous_status": before[a].execution_status} for a in corrected]
    assert trail[-2].execution_id is None
    assert trail[-2].event_data == {
        "previous_status": status, "corrected_agent_ids": corrected,
        "agent_ids_without_attempt": [a for a in AGENT_IDS if a not in attempts]}
    assert trail[-1].event_data == {"from": status, "to": "INTERRUPTED"}

    assert reconcile_interrupted_runs(factory) == 0
    assert len(events(factory, run_id)) == len(trail)


@pytest.mark.parametrize("status", ["INCOMPLETE", "COMPLETED", "FAILED", "INTERRUPTED"])
def test_reconciliation_ignores_settled_runs(factory, status):
    run_id = seed_run(factory, status, {"ADV-01": ["FAILED"]})
    assert reconcile_interrupted_runs(factory) == 0
    assert run_status(factory, run_id) == status and events(factory, run_id) == []


def test_a_run_interrupted_before_any_attempt_is_recovered_by_starts(factory):
    """API_CONTRACT.md §11.2, first row."""
    run_id = new_run(factory)
    reconcile_interrupted_runs(factory)
    for agent_id in ADVOCATE_IDS:
        accepted = retry_and_run(factory, run_id, agent_id, FakeClient())
        assert (accepted.kind, accepted.attempt_number) == ("START", 1)
    assert run_status(factory, run_id) == "COMPLETED"


def test_judges_that_never_started_are_recovered_by_starts(factory):
    """API_CONTRACT.md §11.2, third row."""
    run_id = seed_run(factory, "ADVOCATES_RUNNING", ALL_ADVOCATES)
    reconcile_interrupted_runs(factory)
    for judge_id in JUDGE_IDS:
        assert retry_and_run(factory, run_id, judge_id, FakeClient()).kind == "START"
    assert run_status(factory, run_id) == "COMPLETED"


def test_completed_judges_receive_the_stored_arguments(factory):
    run_id = execute_run(factory, FakeClient())
    rows = latest(factory, run_id)
    for judge_id in JUDGE_IDS:
        assert json.loads(rows[judge_id].input_snapshot["user_message"]) == [
            rows[a].validated_output for a in ADVOCATE_IDS]
    with factory() as s:
        assert s.get_one(CaseRun, run_id).completed_at is not None
