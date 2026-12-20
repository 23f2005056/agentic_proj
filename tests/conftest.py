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


# ---- database fixtures (SQLite test databases only; never a real database) ----
from pathlib import Path

from alembic import command
from alembic.config import Config

from app.db.session import build_engine

ALEMBIC_INI = Path(__file__).resolve().parents[1] / "backend" / "alembic.ini"


def alembic_config() -> Config:
    return Config(str(ALEMBIC_INI))


@pytest.fixture
def engine(tmp_path):
    """A fresh, isolated SQLite database migrated to head with the real migration."""
    eng = build_engine(f"sqlite:///{tmp_path / 'test.db'}")
    cfg = alembic_config()
    with eng.begin() as connection:
        cfg.attributes["connection"] = connection
        command.upgrade(cfg, "head")
    yield eng
    eng.dispose()


@pytest.fixture
def session(engine):
    from sqlalchemy.orm import Session

    with Session(engine, expire_on_commit=False) as s:
        yield s
