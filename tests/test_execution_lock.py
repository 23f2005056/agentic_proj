"""One backend at a time may start agents on a database (API_CONTRACT.md §11.3).

Real applications on a disposable PostgreSQL database, with a mocked provider.
"""

import asyncio
import uuid

import httpx
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text

from app.db.execution_lock import ExecutionLock, ExecutionLockHeldError, ExecutionLockLostError
from app.db.session import build_engine, create_session_factory
from app.main import StartupReconciliationError, create_app
from test_local_execution import (
    ALL_IDS, AUTH, HERE, TrackingProvider, idle, settings, start)
from tribunal_fakes import run_status, seed_run, statuses

HOLDERS = ("SELECT pid FROM pg_locks WHERE locktype = 'advisory' AND granted AND database = "
           "(SELECT oid FROM pg_database WHERE datname = current_database())")


@pytest.fixture
def backend(pg_url):
    """Builds a client for a separate backend on the same database."""
    def build(provider=None, **kw):
        return TestClient(create_app(
            settings(database_url=pg_url, **kw),
            provider_transport=httpx.MockTransport(provider or TrackingProvider())), client=HERE)
    return build


@pytest.fixture
def factory(pg_engine):
    return create_session_factory(pg_engine)


def holders(factory):
    with factory() as s:
        return s.scalars(text(HOLDERS)).all()


def cut_connection(factory):
    """End the lock's connection, as a database or network failure would."""
    [pid] = holders(factory)
    with factory() as s:
        s.execute(text("SELECT pg_terminate_backend(:pid, 5000)"), {"pid": pid})


def wait_for_a_call(client, provider):
    async def called():
        while not provider.active:
            await asyncio.sleep(0.01)
    client.portal.call(called)


def test_a_second_backend_cannot_start_and_changes_nothing(backend, factory):
    first, second = TrackingProvider(), TrackingProvider()
    first.gate = asyncio.Event()
    with backend(first) as client:
        run_id = uuid.UUID(start(client).json()["run_id"])
        wait_for_a_call(client, first)
        before = (run_status(factory, run_id), statuses(factory, run_id))
        for _ in range(2):  # a refused backend leaves nothing behind either
            with pytest.raises(ExecutionLockHeldError) as error:
                with backend(second):
                    pytest.fail("the second backend started")
            assert "postgres" not in str(error.value)
        assert (run_status(factory, run_id), statuses(factory, run_id)) == before
        client.portal.call(first.gate.set)
        idle(client)
    assert run_status(factory, run_id) == "COMPLETED"
    assert first.order == ALL_IDS and first.peak == 1 and second.requests == []


def test_a_read_only_backend_starts_without_interrupting_the_run(backend, factory):
    provider = TrackingProvider()
    provider.gate = asyncio.Event()
    with backend(provider) as client:
        run_id = uuid.UUID(start(client).json()["run_id"])
        with backend(tribunal_local_execution=False) as reader:
            run = reader.get(f"/api/runs/{run_id}", headers=AUTH).json()["run"]
            assert run["run_status"] in ("CREATED", "ADVOCATES_RUNNING")
        client.portal.call(provider.gate.set)
        idle(client)
    assert run_status(factory, run_id) == "COMPLETED" and provider.order == ALL_IDS


def test_the_lock_is_released_on_shutdown(backend, factory):
    for _ in range(2):
        with backend():
            assert len(holders(factory)) == 1
        assert holders(factory) == []


def test_a_read_only_backend_reconciles_and_keeps_no_lock(backend, factory):
    run_id = seed_run(factory, "ADVOCATES_RUNNING", {"ADV-01": ["RUNNING"]})
    with backend(tribunal_local_execution=False):
        assert run_status(factory, run_id) == "INTERRUPTED" and holders(factory) == []
        with backend():
            assert len(holders(factory)) == 1


def test_a_failed_startup_releases_the_lock(backend, factory, monkeypatch):
    def fail(_):
        assert len(holders(factory)) == 1  # taken before anything is reconciled
        raise RuntimeError("SECRET")

    with monkeypatch.context() as patch:
        patch.setattr("app.main.reconcile_interrupted_runs", fail)
        with pytest.raises(StartupReconciliationError) as error:
            with backend():
                pytest.fail("the backend started")
    assert "SECRET" not in str(error.value) and holders(factory) == []
    with backend():
        pass


def test_a_lost_connection_is_replaced_while_the_lock_is_free(backend, factory):
    provider = TrackingProvider()
    provider.gate = asyncio.Event()
    with backend(provider) as client:
        run_id = uuid.UUID(start(client).json()["run_id"])
        wait_for_a_call(client, provider)
        cut_connection(factory)
        client.portal.call(provider.gate.set)
        idle(client)
        assert len(holders(factory)) == 1
    assert run_status(factory, run_id) == "COMPLETED" and provider.order == ALL_IDS


def test_without_the_lock_no_further_call_is_made(backend, factory, pg_url):
    """The connection is lost and another backend takes the lock."""
    provider = TrackingProvider()
    provider.gate = asyncio.Event()
    engine = build_engine(pg_url)
    other = ExecutionLock(engine)
    try:
        with backend(provider) as client:
            run_id = uuid.UUID(start(client).json()["run_id"])
            wait_for_a_call(client, provider)
            cut_connection(factory)
            assert other.acquire()
            client.portal.call(provider.gate.set)
            idle(client)
            assert provider.order == ["ADV-01"]  # it was already being answered
            assert run_status(factory, run_id) == "INCOMPLETE"
            assert statuses(factory, run_id)["ADV-02"] == (1, "FAILED")

            for path in ("/api/cases/TRB-JS-001/run", f"/api/runs/{run_id}/retry/ADV-02"):
                response = start(client) if path.endswith("run") else client.post(
                    path, headers=AUTH)
                assert response.status_code == 500
                assert response.json()["error"]["code"] == "INTERNAL_ERROR"
            assert client.get("/api/runs", headers=AUTH).json()["total"] == 1

            other.release()  # it works again without a restart
            assert client.post(
                f"/api/runs/{run_id}/retry/ADV-02", headers=AUTH).status_code == 202
            idle(client)
        assert provider.order == ["ADV-01", "ADV-02"]
    finally:
        other.release()
        engine.dispose()


def test_a_released_lock_is_never_taken_again(pg_engine):
    lock = ExecutionLock(pg_engine)
    assert lock.acquire()
    lock.ensure_held()
    lock.release()
    lock.release()
    with pytest.raises(ExecutionLockLostError):
        lock.ensure_held()
    assert holders(create_session_factory(pg_engine)) == []
