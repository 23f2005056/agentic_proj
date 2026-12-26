"""Local execution: the flag, who may call, and complete runs through the HTTP API.

Uses the real application, orchestrator, judge stage and provider adapter. Only the
network is replaced, by httpx.MockTransport. Most tests run on both databases.
"""

import asyncio
import json
import uuid

import httpx
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from app.agents.canonical import CANONICAL_CHARGE_SHEET
from app.agents.registry import ADVOCATE_IDS, JUDGE_IDS
from app.config import Settings
from app.db.models import AgentExecution
from app.db.session import create_session_factory
from app.main import create_app
from test_judge_stage import Provider
from tribunal_fakes import FakeJudgeStage, run_status, seed_run, statuses, transitions

CODE = "local-code"
AUTH = {"X-Tribunal-Access-Code": CODE}
RUN = "/api/cases/TRB-JS-001/run"
SHEET = {**CANONICAL_CHARGE_SHEET, "notes": ""}
LOCAL = {"environment": "development", "tribunal_local_execution": True}
UNREACHABLE = "postgresql+psycopg://u:p@127.0.0.1:1/db"  # never connected to
ALL_IDS = list(ADVOCATE_IDS + JUDGE_IDS)
HERE, ELSEWHERE = ("127.0.0.1", 50000), ("192.168.1.20", 50000)


def settings(**kw):
    return Settings(_env_file=None, **{
        "tribunal_access_code": CODE, "openrouter_api_key": "sk-test", **LOCAL, **kw})


class TrackingProvider(Provider):
    """Counts overlapping calls, and can hold every call until ``gate`` is set."""

    active = peak = 0
    gate = None

    async def __call__(self, request):
        self.active += 1
        self.peak = max(self.peak, self.active)
        try:
            await asyncio.sleep(0.01)
            while self.gate is not None and not self.gate.is_set():
                await asyncio.sleep(0.01)
            return await super().__call__(request)
        finally:
            self.active -= 1

    @property
    def order(self):
        return [agent_id for agent_id, _ in self.requests]


@pytest.fixture
def factory(any_engine):
    return create_session_factory(any_engine)


def local_client(factory, provider, caller=HERE, **kw):
    app = create_app(settings(**kw), provider_transport=httpx.MockTransport(provider))
    app.state.engine = factory.kw["bind"]
    return TestClient(app, client=caller)


def idle(client):
    client.portal.call(client.app.state.orchestrator.wait_idle)


def start(client, **headers):
    return client.post(RUN, headers={**AUTH, **headers}, json=SHEET)


def paths(app):
    return {(m, p) for p, ops in app.openapi()["paths"].items() for m in ops}


# ---- when the routes exist ----

ACTIONS = {("post", "/api/cases/{case_id}/run"), ("post", "/api/runs/{run_id}/retry/{agent_id}")}


def test_execution_is_off_by_default():
    assert Settings(_env_file=None).tribunal_local_execution is False
    assert Settings(_env_file=None).local_execution_enabled is False


@pytest.mark.parametrize(("environment", "enabled"), [
    ({"TRIBUNAL_LOCAL_EXECUTION": "true", "ENVIRONMENT": "development"}, True),
    ({"TRIBUNAL_LOCAL_EXECUTION": "false", "ENVIRONMENT": "development"}, False),
    ({"ENVIRONMENT": "development"}, False),
    # A server that forgot to say what it is must not count as local.
    ({"TRIBUNAL_LOCAL_EXECUTION": "true"}, False),
    ({"TRIBUNAL_LOCAL_EXECUTION": "true", "ENVIRONMENT": "test"}, False),
    ({"TRIBUNAL_LOCAL_EXECUTION": "true", "ENVIRONMENT": "production"}, False),
])
def test_the_routes_and_the_signal_follow_the_environment(monkeypatch, environment, enabled):
    for name, value in environment.items():
        monkeypatch.setenv(name, value)
    app = create_app(Settings(_env_file=None))
    assert (ACTIONS <= paths(app)) is enabled
    assert bool(ACTIONS & paths(app)) is enabled
    expected = {"status": "ok", "database": "unavailable"}
    if enabled:
        expected["local_execution"] = True
    assert TestClient(app).get("/api/health").json() == expected


def test_production_never_registers_the_routes():
    """Not with the flag, and not even when a judge stage is passed in."""
    app = create_app(settings(environment="production"), judge_stage=FakeJudgeStage())
    assert not ACTIONS & paths(app)
    with TestClient(app, client=HERE) as client:
        for path in (RUN, f"/api/runs/{uuid.uuid4()}/retry/ADV-01"):
            response = client.post(path, headers=AUTH, json=SHEET)
            assert (response.status_code, response.json()["error"]["code"]) == (404, "NOT_FOUND")
        assert "local_execution" not in client.get("/api/health").json()


# ---- who may call ----


@pytest.mark.parametrize("path", [RUN, f"/api/runs/{uuid.uuid4()}/retry/ADV-01"])
def test_the_access_code_is_checked_before_the_caller_and_the_body(path):
    app = create_app(settings())  # no database: reaching it would give 500
    for caller in (HERE, ELSEWHERE):
        for headers in ({}, {"X-Tribunal-Access-Code": "wrong"}):
            response = TestClient(app, client=caller).post(path, headers=headers, content=b"{bad")
            assert response.status_code == 401


def test_other_computers_cannot_start_or_retry(engine):
    factory, provider = create_session_factory(engine), TrackingProvider()
    run_id = seed_run(factory, "INCOMPLETE", {"ADV-01": ["FAILED"]})
    with local_client(factory, provider, caller=ELSEWHERE) as client:
        for path in (RUN, f"/api/runs/{run_id}/retry/ADV-01"):
            assert client.post(path, headers=AUTH, json={}).status_code == 404
        assert client.get("/api/runs", headers=AUTH).json()["total"] == 1
    assert provider.requests == []


@pytest.mark.parametrize("caller", ["127.0.0.1", "::1"])
def test_this_computer_may_start(engine, caller):
    with local_client(create_session_factory(engine), TrackingProvider(), (caller, 1)) as client:
        assert start(client).status_code == 202
        idle(client)


# ---- complete runs ----


def test_a_run_calls_seven_agents_one_at_a_time_in_order(factory):
    provider = TrackingProvider()
    with local_client(factory, provider) as client:
        created = start(client)
        assert created.status_code == 202, created.text
        idle(client)
    assert provider.order == ALL_IDS and provider.peak == 1
    run_id = uuid.UUID(created.json()["run_id"])
    assert transitions(factory, run_id) == [
        ("CREATED", "ADVOCATES_RUNNING"), ("ADVOCATES_RUNNING", "JUDGES_RUNNING"),
        ("JUDGES_RUNNING", "COMPLETED")]

    # Persisted: a new process reads the same results and calls nobody.
    with local_client(factory, provider) as client:
        body = client.get(f"/api/runs/{run_id}", headers=AUTH).json()
        audit = client.get(f"/api/runs/{run_id}/audit", headers=AUTH).json()
    assert body["run"]["run_status"] == "COMPLETED"
    assert all(a["attempts"][0]["validated_output"]["agent_id"] == a["agent_id"]
               for a in body["agents"])
    started = [e["event_data"]["agent_id"] for e in audit["events"]
               if e["event_type"] == "EXECUTION_STARTED"]
    assert started == ALL_IDS and len(provider.requests) == 7


def test_the_judges_get_identical_input_and_nothing_from_each_other(factory):
    provider = TrackingProvider()
    with local_client(factory, provider) as client:
        start(client)
        idle(client)
    judges = [provider.sent_to(judge_id)[0]["messages"] for judge_id in JUDGE_IDS]
    assert len({user["content"] for _, user in judges}) == 1  # byte-identical
    assert len({system["content"] for system, _ in judges}) == 3  # each its own profile
    # Every mocked judge answer carries the marker MARK-JUD-..; none reaches another call.
    assert "MARK-JUD" not in json.dumps(judges)
    advocates = [provider.sent_to(a)[0]["messages"] for a in ADVOCATE_IDS]
    assert "Position of ADV" not in json.dumps(advocates)
    assert all(f"Position of {a}." in judges[0][1]["content"] for a in ADVOCATE_IDS)


def test_two_tabs_cannot_start_two_runs(factory):
    provider = TrackingProvider()
    provider.gate = asyncio.Event()
    with local_client(factory, provider) as client:
        first = start(client, **{"Idempotency-Key": "tab-1"})
        run_id = first.json()["run_id"]
        for headers in ({"Idempotency-Key": "tab-2"}, {}):
            refused = start(client, **headers)
            assert refused.status_code == 409
            body = refused.json()["error"]
            assert body["code"] == "RUN_ALREADY_ACTIVE"
            assert body["details"][0]["run_id"] == run_id
        replay = start(client, **{"Idempotency-Key": "tab-1"})
        assert (replay.status_code, replay.json()["run_id"]) == (200, run_id)
        client.portal.call(provider.gate.set)
        idle(client)
        assert provider.order == ALL_IDS and provider.peak == 1

        # The refused key was not used up, and a finished run blocks nobody.
        assert start(client, **{"Idempotency-Key": "tab-2"}).status_code == 202
        idle(client)
        assert client.get("/api/runs", headers=AUTH).json()["total"] == 2
    assert provider.order == ALL_IDS * 2 and provider.peak == 1


def test_a_retry_waits_for_another_active_run(factory):
    provider = TrackingProvider({"ADV-01": [httpx.Response(500, json={})]})
    with local_client(factory, provider) as client:
        url = f"/api/runs/{start(client).json()['run_id']}/retry/ADV-01"
        idle(client)
        provider.gate = asyncio.Event()
        active = start(client).json()["run_id"]
        refused = client.post(url, headers=AUTH)
        assert (refused.status_code, refused.json()["error"]["code"]) == (
            409, "RUN_ALREADY_ACTIVE")
        assert refused.json()["error"]["details"][0]["run_id"] == active
        client.portal.call(provider.gate.set)
        idle(client)
        assert client.post(url, headers=AUTH).status_code == 202  # no attempt was used up
        idle(client)
    assert provider.peak == 1


# ---- failure, retry and interruption ----


def test_a_failed_advocate_blocks_the_judges_until_a_manual_retry(factory):
    provider = TrackingProvider({"ADV-02": [httpx.Response(500, json={})]})
    with local_client(factory, provider) as client:
        url = f"/api/runs/{start(client).json()['run_id']}"
        idle(client)
        run = client.get(url, headers=AUTH).json()["run"]
        assert (run["run_status"], run["retryable_agent_ids"]) == ("INCOMPLETE", ["ADV-02"])
        assert provider.order == list(ADVOCATE_IDS)  # once each: nothing is retried by itself

        refused = client.post(f"{url}/retry/ADV-01", headers=AUTH)
        assert refused.status_code == 409
        assert refused.json()["error"]["details"] == [{"reason": "NOT_RETRYABLE_STATUS"}]

        assert client.post(f"{url}/retry/ADV-02", headers=AUTH).status_code == 202
        idle(client)
        assert client.get(url, headers=AUTH).json()["run"]["run_status"] == "COMPLETED"
    assert provider.order == [*ADVOCATE_IDS, "ADV-02", *JUDGE_IDS] and provider.peak == 1


def test_a_judge_can_be_retried_once_and_the_others_are_kept(factory):
    error = httpx.Response(500, json={})
    provider = TrackingProvider({"JUD-02": [error, error]})
    with local_client(factory, provider) as client:
        run_id = uuid.UUID(start(client).json()["run_id"])
        idle(client)
        url = f"/api/runs/{run_id}/retry/JUD-02"
        assert client.post(url, headers=AUTH).status_code == 202
        idle(client)
        again = client.post(url, headers=AUTH)
        assert again.json()["error"]["details"] == [{"reason": "ATTEMPT_LIMIT_REACHED"}]
    assert run_status(factory, run_id) == "INCOMPLETE"
    assert statuses(factory, run_id) == {
        **{a: (1, "COMPLETED") for a in ALL_IDS}, "JUD-02": (2, "FAILED")}
    assert provider.order == [*ALL_IDS, "JUD-02"]


def test_a_restart_interrupts_the_run_and_calls_nobody_until_a_retry(factory):
    provider = TrackingProvider()
    provider.gate = asyncio.Event()
    with local_client(factory, provider, database_url=UNREACHABLE) as client:
        run_id = uuid.UUID(start(client).json()["run_id"])

        async def first_call():
            while not provider.active:
                await asyncio.sleep(0.01)

        client.portal.call(first_call)
    provider.gate = None

    with local_client(factory, provider, database_url=UNREACHABLE) as client:
        idle(client)
        assert provider.requests == []
        run = client.get(f"/api/runs/{run_id}", headers=AUTH).json()["run"]
        assert (run["run_status"], run["retryable_agent_ids"]) == (
            "INTERRUPTED", list(ADVOCATE_IDS))
        for agent_id in ADVOCATE_IDS:
            url = f"/api/runs/{run_id}/retry/{agent_id}"
            assert client.post(url, headers=AUTH).status_code == 202
            idle(client)
    assert run_status(factory, run_id) == "COMPLETED"
    assert provider.order == ALL_IDS


# ---- duplicates ----


def test_a_repeated_start_with_the_same_key_creates_one_run(factory):
    provider = TrackingProvider()
    with local_client(factory, provider) as client:
        responses = [start(client, **{"Idempotency-Key": "one-click"}) for _ in range(3)]
        idle(client)
        assert client.get("/api/runs", headers=AUTH).json()["total"] == 1
    assert [r.status_code for r in responses] == [202, 200, 200]
    assert len({r.json()["run_id"] for r in responses}) == 1
    assert provider.order == ALL_IDS


def test_a_repeated_retry_creates_one_attempt(factory):
    provider = TrackingProvider({"ADV-01": [httpx.Response(500, json={})]})
    with local_client(factory, provider) as client:
        run_id = uuid.UUID(start(client).json()["run_id"])
        idle(client)
        provider.gate = asyncio.Event()
        url = f"/api/runs/{run_id}/retry/ADV-01"
        codes = [client.post(url, headers=AUTH).status_code for _ in range(3)]
        client.portal.call(provider.gate.set)
        idle(client)
    assert codes == [202, 409, 409]
    with factory() as session:
        attempts = session.scalars(select(AgentExecution.attempt_number).where(
            AgentExecution.run_id == run_id, AgentExecution.agent_id == "ADV-01")).all()
    assert sorted(attempts) == [1, 2]


def test_without_a_provider_key_the_run_fails_safely(engine):
    factory, provider = create_session_factory(engine), TrackingProvider()
    with local_client(factory, provider, openrouter_api_key=None) as client:
        run_id = uuid.UUID(start(client).json()["run_id"])
        idle(client)
    assert provider.requests == [] and run_status(factory, run_id) == "INCOMPLETE"
