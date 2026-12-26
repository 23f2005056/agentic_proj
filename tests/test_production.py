"""Settings and behaviour that only a public deployment has. No network, no database."""
import re
from pathlib import Path

import certifi
import pytest
from alembic import command
from fastapi.testclient import TestClient
from pydantic import ValidationError

from app.api import attempt_limit
from app.api.attempt_limit import MAX_FAILURES, WINDOW_SECONDS, AttemptLimiter
from app.config import Settings
from app.db.session import DatabaseNotConfiguredError, create_db_engine
from app.main import create_app
from conftest import alembic_config

ROOT = Path(__file__).resolve().parents[1]
CODE = "the-right-code"
SITE = "https://site.example"
PASSWORD = "SECRET-DB-PASS"
BASE = f"postgresql+psycopg://postgres.ref:{PASSWORD}@pooler.example"
CA = Path(certifi.where()).as_posix()  # any real root certificates will do
GOOD_URL = f"{BASE}:5432/postgres?sslmode=verify-full&sslrootcert={CA}"


def settings(**overrides) -> Settings:
    values = {"environment": "production", "render": True, "cors_origins": SITE,
              "tribunal_access_code": CODE}
    return Settings(_env_file=None, **(values | overrides))


# ---- database TLS ----

def test_production_accepts_a_verified_connection():
    engine = create_db_engine(settings(database_url=GOOD_URL))
    _, options = engine.dialect.create_connect_args(engine.url)
    assert (options["sslmode"], options["sslrootcert"]) == ("verify-full", CA)
    engine.dispose()


@pytest.fixture
def bad_files(tmp_path):
    (tmp_path / "empty.crt").write_text("")
    (tmp_path / "text.crt").write_text("not a certificate")
    (tmp_path / "broken.crt").write_text(
        "-----BEGIN CERTIFICATE-----\nAAAA\n-----END CERTIFICATE-----\n")
    return tmp_path.as_posix()


@pytest.mark.parametrize("tail, message", [
    (":5432/postgres", "sslmode"),
    (f":5432/postgres?sslrootcert={CA}", "sslmode"),
    *[(f":5432/postgres?sslmode={mode}&sslrootcert={CA}", "sslmode")
      for mode in ("disable", "allow", "prefer", "require", "verify-ca", "")],
    (f":5432/postgres?sslmode=verify-full&sslmode=disable&sslrootcert={CA}", "sslmode"),
    (":5432/postgres?sslmode=verify-full", "sslrootcert"),
    (":5432/postgres?sslmode=verify-full&sslrootcert=system", "sslrootcert"),
    (":5432/postgres?sslmode=verify-full&sslrootcert=FILES/missing.crt", "sslrootcert"),
    (":5432/postgres?sslmode=verify-full&sslrootcert=FILES", "sslrootcert"),
    (":5432/postgres?sslmode=verify-full&sslrootcert=FILES/empty.crt", "sslrootcert"),
    (":5432/postgres?sslmode=verify-full&sslrootcert=FILES/text.crt", "sslrootcert"),
    (":5432/postgres?sslmode=verify-full&sslrootcert=FILES/broken.crt", "sslrootcert"),
    (f":6543/postgres?sslmode=verify-full&sslrootcert={CA}", "session pooler"),
])
def test_production_refuses_an_insecure_database_at_startup(tail, message, bad_files):
    url = BASE + tail.replace("FILES", bad_files)
    with pytest.raises(DatabaseNotConfiguredError, match=message) as caught:
        with TestClient(create_app(settings(database_url=url))):
            pass
    for hidden in (PASSWORD, "pooler.example", bad_files):
        assert hidden not in str(caught.value)


def test_development_does_not_need_tls():
    local = Settings(_env_file=None, environment="development",
                     database_url="postgresql+psycopg://u:p@127.0.0.1:5433/postgres")
    create_db_engine(local).dispose()


@pytest.mark.parametrize("given", ["DATABASE_URL", "-x url"])
def test_a_production_migration_needs_verified_tls(monkeypatch, capsys, given):
    """``--sql`` only prints, so this shows the check without a connection."""
    def migrate(url):
        cfg = alembic_config()
        if given == "-x url":
            cfg.cmd_opts = type("Options", (), {"x": [f"url={url}"]})()
        else:
            monkeypatch.setenv("DATABASE_URL", url)
        command.upgrade(cfg, "head", sql=True)

    monkeypatch.setenv("ENVIRONMENT", "production")
    with pytest.raises(DatabaseNotConfiguredError, match="sslmode"):
        migrate(f"{BASE}:5432/postgres?sslmode=require")
    migrate(GOOD_URL)
    assert "CREATE TABLE case_runs" in capsys.readouterr().out
    monkeypatch.setenv("ENVIRONMENT", "development")
    migrate(f"{BASE}:5432/postgres")


# ---- settings ----

def test_render_needs_the_production_environment(monkeypatch):
    monkeypatch.setenv("RENDER", "true")
    with pytest.raises(ValidationError, match="ENVIRONMENT must be production"):
        Settings(_env_file=None)
    monkeypatch.setenv("ENVIRONMENT", "production")
    assert Settings(_env_file=None).render is True


def test_a_rejected_setting_does_not_print_the_secrets():
    with pytest.raises(ValidationError) as caught:
        settings(cors_origins="*", database_url=PASSWORD, openrouter_api_key="SECRET-KEY")
    for hidden in (PASSWORD, "SECRET-KEY", CODE, "input_value"):
        assert hidden not in str(caught.value)


# ---- routes ----

DOCUMENTATION = ["/docs", "/docs/oauth2-redirect", "/redoc", "/openapi.json"]


@pytest.mark.parametrize("path", DOCUMENTATION)
def test_documentation_is_served_in_development_only(path):
    assert TestClient(create_app(settings())).get(path).status_code == 404
    local = Settings(_env_file=None, environment="development")
    assert TestClient(create_app(local)).get(path).status_code == 200


def test_production_serves_only_the_five_read_routes():
    app = create_app(settings(tribunal_local_execution=True))
    assert {(method.upper(), path) for path, item in app.openapi()["paths"].items()
            for method in item} == {
        ("GET", "/api/health"), ("GET", "/api/cases/{case_id}"), ("GET", "/api/runs"),
        ("GET", "/api/runs/{run_id}"), ("GET", "/api/runs/{run_id}/audit")}
    client = TestClient(app)
    for path in ("/api/cases/TRB-JS-001/run", "/api/runs/x/retry/ADV-01"):
        response = client.post(path, headers={"X-Tribunal-Access-Code": CODE}, json={})
        assert response.status_code == 404


# ---- repeated wrong access codes ----
# An unknown run needs no database: a malformed id is 404 once the code is accepted.

class Clock:
    now = 1000.0

    def __call__(self):
        return self.now


class Caller:
    def __init__(self, peer="10.0.0.1", **overrides):
        self.app = create_app(settings(**overrides))
        self.clock = Clock()
        self.app.state.attempt_limiter = AttemptLimiter(self.clock)
        self.peer = peer

    def get(self, code=None, address=None, peer=None, headers=()):
        sent = [*headers, ("Origin", SITE)]
        if code is not None:
            sent.append(("X-Tribunal-Access-Code", code))
        if address is not None:
            sent.append(("CF-Connecting-IP", address))
        client = TestClient(self.app, client=(peer or self.peer, 1), raise_server_exceptions=False)
        return client.get("/api/runs/malformed", headers=sent)

    def fail(self, times=MAX_FAILURES, **where):
        for _ in range(times):
            assert self.get("wrong", **where).status_code == 401


@pytest.fixture(autouse=True)
def no_database(monkeypatch):
    """The session dependency needs an engine, but nothing here queries it."""
    from app.db import session as module
    monkeypatch.setattr(module, "get_engine", lambda app: None)


A, B = "203.0.113.7", "198.51.100.9"


def test_a_client_is_refused_after_too_many_wrong_codes(caplog):
    caller = Caller()
    caller.fail(address=A)
    for code in ("wrong", CODE):  # the right code too, or guessing could go on
        response = caller.get(code, A)
        assert response.status_code == 429
        assert response.json() == {"error": {
            "code": "RATE_LIMITED", "message": "Too many incorrect access codes. Try again later.",
            "details": [{"retry_after_seconds": WINDOW_SECONDS}]}}
        assert response.headers["retry-after"] == str(WINDOW_SECONDS)
        assert response.headers["access-control-allow-origin"] == SITE
    assert "reached 10 incorrect access codes" in caplog.text
    assert A not in caplog.text and "wrong" not in caplog.text


def test_another_client_is_not_affected():
    caller = Caller()
    caller.fail(address=A)
    assert caller.get(CODE, B).status_code == 404


def test_the_client_may_try_again_after_the_window():
    caller = Caller()
    caller.fail(address=A)
    caller.clock.now += WINDOW_SECONDS - 1
    refused = caller.get(CODE, A)
    assert (refused.status_code, refused.headers["retry-after"]) == (429, "1")
    caller.clock.now += 1
    assert caller.get(CODE, A).status_code == 404


def test_refused_requests_do_not_extend_the_wait():
    caller = Caller()
    caller.fail(address=A)
    for _ in range(20):
        caller.clock.now += 10
        assert caller.get("wrong", A).status_code == 429
    caller.clock.now += WINDOW_SECONDS - 200
    assert caller.get(CODE, A).status_code == 404


def test_legitimate_use_is_never_limited():
    caller = Caller()
    caller.fail(MAX_FAILURES - 1, address=A)
    for _ in range(100):
        assert caller.get(CODE, A).status_code == 404
        assert caller.get(None, A).status_code == 401  # no code: not a guess
        assert caller.get("", A).status_code == 401
    # Correct requests do not clear the count either.
    caller.fail(1, address=A)
    assert caller.get(CODE, A).status_code == 429


def test_public_routes_are_not_limited():
    caller = Caller()
    caller.fail(address=A)
    response = TestClient(caller.app).get(
        "/api/cases/TRB-JS-001", headers={"CF-Connecting-IP": A})
    assert response.status_code == 200


def test_nothing_is_counted_while_no_code_is_configured():
    caller = Caller(tribunal_access_code=None)
    caller.fail(MAX_FAILURES * 2, address=A)


def test_on_render_a_forged_forwarding_header_changes_nothing():
    """Also when uvicorn believed it and put it in the connection's address."""
    caller = Caller()
    for n in range(MAX_FAILURES):
        forged = [("X-Forwarded-For", f"192.0.2.{n}"), ("True-Client-IP", f"192.0.2.{n}")]
        assert caller.get("wrong", A, peer=f"192.0.2.{n}", headers=forged).status_code == 401
    assert caller.get(CODE, A, peer="192.0.2.99").status_code == 429


@pytest.mark.parametrize("headers", [
    [], [("CF-Connecting-IP", "nonsense")],
    [("CF-Connecting-IP", A), ("CF-Connecting-IP", B)],
], ids=["missing", "invalid", "repeated"])
def test_on_render_unidentified_clients_share_one_count(headers):
    caller = Caller()
    for n in range(MAX_FAILURES):
        assert caller.get("wrong", peer=f"192.0.2.{n}", headers=headers).status_code == 401
    assert caller.get(CODE, peer="192.0.2.99", headers=headers).status_code == 429
    assert caller.get(CODE, A).status_code == 404


def test_elsewhere_no_header_is_believed():
    caller = Caller(render=False)
    for n in range(MAX_FAILURES):
        forged = [("X-Forwarded-For", f"192.0.2.{n}")]
        assert caller.get("wrong", f"192.0.2.{n}", headers=forged).status_code == 401
    assert caller.get(CODE, B).status_code == 429
    assert caller.get(CODE, B, peer="10.0.0.2").status_code == 404


def test_an_ipv6_client_is_its_64_network():
    caller = Caller()
    for n in range(MAX_FAILURES):
        assert caller.get("wrong", f"2001:db8:0:1::{n:x}").status_code == 401
    assert caller.get(CODE, "2001:db8:0:1:ffff::1").status_code == 429
    assert caller.get(CODE, "2001:db8:0:2::1").status_code == 404
    caller.fail(address=A)
    assert caller.get(CODE, f"::ffff:{A}").status_code == 429


def test_the_memory_is_bounded(monkeypatch):
    monkeypatch.setattr(attempt_limit, "MAX_CLIENTS", 3)
    limiter = AttemptLimiter(Clock())
    for _ in range(MAX_FAILURES):
        for client in ("a", "b", "c"):
            limiter.record_failure(client)
    limiter.record_failure("d")
    assert [limiter.retry_after(c) is not None for c in "abcd"] == [False, True, True, False]


# ---- dependencies ----

def test_production_requirements_leave_out_the_test_packages():
    def names(file):
        text = (ROOT / "backend" / file).read_text()
        return set(re.findall(r"^([A-Za-z][A-Za-z0-9_-]*)", text, re.MULTILINE))

    assert names("requirements-dev.txt") == {"pytest", "httpx2"}
    assert names("requirements.txt") == {
        "fastapi", "uvicorn", "pydantic", "pydantic-settings", "python-dotenv", "httpx",
        "SQLAlchemy", "psycopg", "alembic"}
