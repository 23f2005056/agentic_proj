import subprocess
import sys
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError

from app.config import Settings
from app.main import create_app

ORIGIN = "https://localhost:5173"


def make_settings(**overrides) -> Settings:
    return Settings(_env_file=None, **overrides)


def client(**overrides) -> TestClient:
    return TestClient(create_app(make_settings(**overrides)))


def test_health_returns_contract_response():
    response = client().get("/api/health")
    assert response.status_code == 200
    assert response.json() == {"status": "ok", "database": "unavailable"}


def test_health_works_without_provider_credentials():
    s = make_settings()
    assert s.openrouter_api_key is None
    assert client().get("/api/health").status_code == 200


def test_health_works_without_database_credentials():
    s = make_settings()
    assert s.database_url is None and s.tribunal_access_code is None
    assert client().get("/api/health").status_code == 200


def test_allowed_development_cors_origin_is_accepted():
    r = client().get("/api/health", headers={"Origin": ORIGIN})
    assert r.headers["access-control-allow-origin"] == ORIGIN


def test_unlisted_origin_is_not_allowed():
    r = client().get("/api/health", headers={"Origin": "http://evil.example"})
    assert "access-control-allow-origin" not in r.headers


def test_production_wildcard_cors_is_rejected():
    with pytest.raises(ValidationError):
        make_settings(environment="production", cors_origins=["*"])
    with pytest.raises(ValidationError):
        make_settings(environment="production", cors_origins="*")


def test_production_explicit_origin_is_accepted():
    s = make_settings(environment="production", cors_origins="https://app.example.com")
    assert s.cors_origins == ["https://app.example.com"]


@pytest.mark.parametrize("value", [0, -1, "abc", 1.5])
def test_invalid_daily_run_limit_is_rejected(value):
    with pytest.raises(ValidationError):
        make_settings(tribunal_daily_run_limit=value)


@pytest.mark.parametrize("value", [0, -5, "abc", 2.5])
def test_invalid_timeout_is_rejected(value):
    with pytest.raises(ValidationError):
        make_settings(tribunal_agent_timeout_seconds=value)


def test_defaults():
    s = make_settings()
    assert s.environment == "development"
    assert s.log_level == "INFO"
    assert s.tribunal_model_id == "qwen/qwen4-35b-a3b"
    assert s.tribunal_daily_run_limit == 3
    assert s.tribunal_agent_timeout_seconds == 120
    assert s.cors_origins == [ORIGIN, "https://127.0.0.1:5173"]


def test_env_variables_are_read(monkeypatch):
    monkeypatch.setenv("TRIBUNAL_DAILY_RUN_LIMIT", "5")
    monkeypatch.setenv("CORS_ORIGINS", '["http://a.example","http://b.example"]')
    s = Settings(_env_file=None)
    assert s.tribunal_daily_run_limit == 5
    assert s.cors_origins == ["http://a.example", "http://b.example"]


def test_secrets_do_not_appear_in_representations_or_responses():
    secrets = {
        "openrouter_api_key": "sk-or-SECRET-KEY-123",
        "database_url": "postgresql://user:SECRET-DB-PASS@host/db",
        "tribunal_access_code": "SECRET-ACCESS-CODE",
    }
    s = make_settings(**secrets)
    for text in (repr(s), str(s), s.model_dump_json(), str(s.model_dump())):
        for secret in secrets.values():
            assert secret not in text
    r = TestClient(create_app(s)).get("/api/health")
    for secret in secrets.values():
        assert secret not in r.text
        assert all(secret not in v for v in r.headers.values())


SECRET_FIELDS = ["openrouter_api_key", "database_url", "tribunal_access_code"]
BLANK_VALUES = ["", " ", "   ", "\t", " \t\n "]


@pytest.mark.parametrize("field", SECRET_FIELDS)
@pytest.mark.parametrize("blank", BLANK_VALUES)
def test_blank_secret_values_become_none(field, blank):
    assert getattr(make_settings(**{field: blank}), field) is None


@pytest.mark.parametrize("field", SECRET_FIELDS)
def test_blank_secret_from_environment_becomes_none(monkeypatch, field):
    monkeypatch.setenv(field.upper(), "   ")
    assert getattr(Settings(_env_file=None), field) is None


def test_non_blank_secret_is_kept():
    s = make_settings(tribunal_access_code="  code  ")
    assert s.tribunal_access_code.get_secret_value() == "  code  "


# ---- the developer's .env file ----


def test_the_suite_ignores_the_env_file_but_the_application_reads_it():
    """conftest.py shuts the file out for tests only. Nothing here opens it."""
    assert Settings.model_config["env_file"] is None
    code = ("from app.config import ENV_FILE, REPO_ROOT, Settings; "
            "print(Settings.model_config['env_file'] == ENV_FILE == REPO_ROOT / '.env')")
    done = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True,
                          timeout=60, cwd=Path(__file__).resolve().parents[1] / "backend")
    assert done.stdout.strip() == "True", done.stderr
