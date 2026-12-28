"""The two versions the course asks for: one LLM for all seven agents, or seven LLMs.

Everything else must be the same in both, so these tests compare what is really sent.
"""

import json
import uuid

import httpx
import pytest
from alembic import command
from pydantic import ValidationError
from sqlalchemy import text

from app.agents.lineup import DEFAULT_VERSION_2_MODELS, complete_lineup
from app.agents.registry import ADVOCATE_IDS, JUDGE_IDS
from app.config import Settings
from app.db.models import CaseRun
from app.db.session import build_engine, create_session_factory
from app.main import create_app
from conftest import alembic_config
from fastapi.testclient import TestClient
from test_local_execution import ALL_IDS, AUTH, RUN, SHEET, TrackingProvider, idle, local_client

MODEL = "qwen/qwen4-35b-a3b"
OTHERS = {"ADV-01": "a/one", "ADV-02": "b/two", "ADV-03": "c/three", "ADV-04": "d/four",
          "JUD-01": "e/five", "JUD-02": "f/six", "JUD-03": "g/seven"}


@pytest.fixture
def factory(any_engine):
    return create_session_factory(any_engine)


def start(client, version=None, **headers):
    url = RUN if version is None else f"{RUN}?version={version}"
    return client.post(url, headers={**AUTH, **headers}, json=SHEET)


def used(provider):
    return {agent_id: body["model"] for agent_id, body in provider.requests}


# ---- the difference, and only the difference ----


def test_version_1_uses_one_model_and_version_2_uses_seven(factory):
    one, two = TrackingProvider(), TrackingProvider()
    with local_client(factory, one) as client:
        first = start(client, 1)
        idle(client)
    with local_client(factory, two) as client:
        second = start(client, 2)
        idle(client)
        runs = {r["tribunal_version"]: r for r in client.get("/api/runs", headers=AUTH).json()["runs"]}
        detail = client.get(f"/api/runs/{second.json()['run_id']}", headers=AUTH).json()
    assert (first.json()["tribunal_version"], second.json()["tribunal_version"]) == (1, 2)
    assert used(one) == dict.fromkeys(ALL_IDS, MODEL)
    assert used(two) == dict(DEFAULT_VERSION_2_MODELS) and len(set(used(two).values())) == 7
    assert {v: r["run_status"] for v, r in runs.items()} == {1: "COMPLETED", 2: "COMPLETED"}
    assert detail["run"]["tribunal_version"] == 2
    assert {a["agent_id"]: a["attempts"][0]["model_id"] for a in detail["agents"]} == used(two)

    # Same order, and apart from the model every request is the same.
    assert one.order == two.order == ALL_IDS
    without_model = [[{**body, "model": None} for _, body in p.requests] for p in (one, two)]
    assert without_model[0] == without_model[1]


def test_a_start_without_a_version_is_version_1(factory):
    provider = TrackingProvider()
    with local_client(factory, provider) as client:
        assert start(client).json()["tribunal_version"] == 1
        idle(client)
    assert set(used(provider).values()) == {MODEL}


@pytest.mark.parametrize("version", ["3", "0", "", "two", "1.0", "PRIVATE"])
def test_another_version_is_refused(engine, version):
    provider = TrackingProvider()
    with local_client(create_session_factory(engine), provider) as client:
        response = start(client, version)
        assert response.status_code == 422 and "PRIVATE" not in response.text
        assert response.json()["error"]["details"][0]["field"] == "version"
        assert client.get("/api/runs", headers=AUTH).json()["total"] == 0
    assert provider.requests == []


@pytest.mark.parametrize("agent_id", ["ADV-03", "JUD-02"])
def test_a_retry_keeps_the_agent_on_its_own_model(factory, agent_id):
    provider = TrackingProvider({agent_id: [httpx.Response(500, json={})]})
    with local_client(factory, provider, tribunal_version_2_models=OTHERS) as client:
        run_id = start(client, 2).json()["run_id"]
        idle(client)
        assert client.post(f"/api/runs/{run_id}/retry/{agent_id}", headers=AUTH).status_code == 202
        idle(client)
        body = client.get(f"/api/runs/{run_id}", headers=AUTH).json()
    assert body["run"]["run_status"] == "COMPLETED"
    assert [b["model"] for b in provider.sent_to(agent_id)] == [OTHERS[agent_id]] * 2
    assert used(provider) == OTHERS


def test_one_key_cannot_mean_both_versions(factory):
    with local_client(factory, TrackingProvider()) as client:
        key = {"Idempotency-Key": "k"}
        first = start(client, 2, **key)
        idle(client)
        assert start(client, 2, **key).json()["run_id"] == first.json()["run_id"]
        refused = start(client, 1, **key)
    assert (refused.status_code, refused.json()["error"]["code"]) == (409, "IDEMPOTENCY_CONFLICT")


def test_the_list_can_show_one_version(factory):
    with local_client(factory, TrackingProvider()) as client:
        ids = {}
        for version in (1, 2):
            ids[version] = start(client, version).json()["run_id"]
            idle(client)
        for version in (1, 2):
            body = client.get(f"/api/runs?version={version}", headers=AUTH).json()
            assert ([r["run_id"] for r in body["runs"]], body["total"]) == ([ids[version]], 1)
            audit = client.get(f"/api/runs/{ids[version]}/audit", headers=AUTH).json()
            assert audit["tribunal_version"] == version
            assert audit["events"][0]["event_data"]["tribunal_version"] == version
        assert client.get("/api/runs", headers=AUTH).json()["total"] == 2
        assert client.get("/api/runs?version=3", headers=AUTH).status_code == 422


# ---- the lineup ----


def test_the_defaults_are_seven_makers():
    assert list(DEFAULT_VERSION_2_MODELS) == list(ADVOCATE_IDS + JUDGE_IDS)
    assert len({model.partition("/")[0] for model in DEFAULT_VERSION_2_MODELS.values()}) == 7


@pytest.mark.parametrize(("chosen", "message"), [
    ({"JUD-01": MODEL}, "seven different"),
    ({"JUD-01": f"{MODEL}:free"}, "seven different"),  # a variant is the same LLM
    ({"JUD-01": f"~{MODEL.upper()}"}, "seven different"),
    ({"JUD-01": "  "}, "blank"),
    ({"JUD-09": "x/y"}, "unknown agent"),
])
def test_a_lineup_that_is_not_seven_models_stops_the_start(chosen, message):
    with pytest.raises(ValidationError, match=message):
        Settings(_env_file=None, tribunal_version_2_models=chosen)


def test_one_model_can_be_replaced_from_the_environment(monkeypatch):
    monkeypatch.setenv("TRIBUNAL_VERSION_2_MODELS", json.dumps({"JUD-01": " new/model "}))
    assert Settings(_env_file=None).tribunal_version_2_models == {
        **DEFAULT_VERSION_2_MODELS, "JUD-01": "new/model"}
    assert complete_lineup({}) == dict(DEFAULT_VERSION_2_MODELS)


def test_the_case_names_the_models_of_both_versions():
    app = create_app(Settings(_env_file=None, tribunal_model_id="x/one"))
    assert TestClient(app).get("/api/cases/TRB-JS-001").json()["versions"] == [
        {"version": 1, "models": dict.fromkeys(ALL_IDS, "x/one")},
        {"version": 2, "models": dict(DEFAULT_VERSION_2_MODELS)},
    ]


# ---- runs recorded before there were two versions ----


def _migrate_an_old_run(engine):
    cfg, run_id = alembic_config(), uuid.uuid4()
    with engine.begin() as connection:
        cfg.attributes["connection"] = connection
        command.downgrade(cfg, "0001")
        connection.execute(
            text("INSERT INTO case_runs (id, case_id, charge_sheet_snapshot, request_hash) "
                 "VALUES (:id, 'TRB-JS-001', '{}', 'h')"),
            {"id": run_id.hex if engine.dialect.name == "sqlite" else run_id})
        command.upgrade(cfg, "head")
    return run_id


def test_an_old_run_becomes_version_1_and_is_kept(any_engine):
    run_id = _migrate_an_old_run(any_engine)
    with create_session_factory(any_engine)() as session:
        assert session.get_one(CaseRun, run_id).tribunal_version == 1


# ---- HTTPS ----


@pytest.mark.parametrize("origins", ["http://site.example", "https://a.example,http://b.example"])
def test_production_refuses_a_site_without_https(origins):
    with pytest.raises(ValidationError, match="https://"):
        Settings(_env_file=None, environment="production", cors_origins=origins)
    Settings(_env_file=None, environment="development", cors_origins=origins)
