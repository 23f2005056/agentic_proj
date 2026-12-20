import pytest

_VARS = [
    "ENVIRONMENT", "LOG_LEVEL", "OPENROUTER_API_KEY", "TRIBUNAL_MODEL_ID", "DATABASE_URL",
    "TRIBUNAL_ACCESS_CODE", "TRIBUNAL_DAILY_RUN_LIMIT", "TRIBUNAL_AGENT_TIMEOUT_SECONDS",
    "CORS_ORIGINS",
]


@pytest.fixture(autouse=True)
def clean_env(monkeypatch):
    """Isolate tests from the developer's real environment."""
    for name in _VARS:
        monkeypatch.delenv(name, raising=False)
