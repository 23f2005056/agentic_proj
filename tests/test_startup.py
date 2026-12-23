"""Startup reconciliation as part of the application lifespan (decision D3)."""

import logging

import pytest
from fastapi.testclient import TestClient

from app.config import Settings
from app.db.session import DatabaseNotConfiguredError, build_engine, create_session_factory
from app.main import StartupReconciliationError, create_app
from tribunal_fakes import FakeClient, FakeJudgeStage, run_status, seed_run

URL = "postgresql+psycopg://someuser:SECRETPW@127.0.0.1:1/db"


def test_without_database_url_startup_skips_reconciliation(monkeypatch):
    monkeypatch.setattr("app.main.reconcile_interrupted_runs", lambda _: pytest.fail("called"))
    with TestClient(create_app(Settings(_env_file=None))) as client:
        assert client.get("/api/health").json() == {"status": "ok", "database": "unavailable"}


def test_startup_reconciles_before_serving(engine):
    factory = create_session_factory(engine)
    run_id = seed_run(factory, "ADVOCATES_RUNNING", {"ADV-01": ["RUNNING"]})
    app = create_app(Settings(_env_file=None, database_url=URL))
    app.state.engine = engine
    with TestClient(app) as client:
        assert run_status(factory, run_id) == "INTERRUPTED"
        assert client.get("/api/health").json() == {"status": "ok", "database": "ok"}


@pytest.mark.parametrize("database", ["unreachable", "unmigrated"])
def test_a_failed_sweep_stops_startup_without_leaking(database, tmp_path, caplog):
    app = create_app(Settings(_env_file=None, database_url=URL))
    if database == "unmigrated":
        app.state.engine = build_engine(f"sqlite:///{tmp_path / 'empty.db'}")
    with caplog.at_level(logging.DEBUG), pytest.raises(StartupReconciliationError) as error:
        with TestClient(app):
            pytest.fail("the application started")
    assert error.value.__cause__ is None
    for secret in ("SECRETPW", "someuser"):
        assert secret not in str(error.value) + caplog.text
    assert app.state.engine is None  # disposed


def test_an_unusable_database_url_stops_startup():
    app = create_app(Settings(_env_file=None, database_url="mysql://u:SECRETPW@h/db"))
    with pytest.raises(DatabaseNotConfiguredError) as error:
        with TestClient(app):
            pytest.fail("the application started")
    assert "SECRETPW" not in str(error.value)


def test_health_reports_a_database_lost_after_startup(pg_url):
    app = create_app(Settings(_env_file=None, database_url=pg_url))
    with TestClient(app) as client:
        assert client.get("/api/health").json()["database"] == "ok"
        app.state.engine.dispose()
        app.state.engine = build_engine(URL)
        assert client.get("/api/health").json() == {"status": "ok", "database": "unavailable"}


def test_reconciliation_calls_no_provider_and_starts_nothing(engine, monkeypatch):
    provider = FakeClient()

    class Context:
        def from_settings(self, *_a, **_k):
            return self

        async def __aenter__(self):
            return provider

        async def __aexit__(self, *_exc):
            return None

    monkeypatch.setattr("app.main.OpenRouterClient", Context())
    factory = create_session_factory(engine)
    run_id = seed_run(factory, "CREATED", {})
    app = create_app(Settings(_env_file=None, database_url=URL), judge_stage=FakeJudgeStage())
    app.state.engine = engine
    with TestClient(app) as client:
        client.portal.call(app.state.orchestrator.wait_idle)
        assert not app.state.orchestrator._tasks
    assert provider.calls == [] and run_status(factory, run_id) == "INTERRUPTED"
