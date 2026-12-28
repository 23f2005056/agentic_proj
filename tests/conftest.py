import os

import pytest

from app.config import Settings

_VARS = [
    "ENVIRONMENT", "LOG_LEVEL", "OPENROUTER_API_KEY", "TRIBUNAL_MODEL_ID", "DATABASE_URL",
    "TRIBUNAL_ACCESS_CODE", "TRIBUNAL_DAILY_RUN_LIMIT", "TRIBUNAL_AGENT_TIMEOUT_SECONDS",
    "CORS_ORIGINS", "TRIBUNAL_LOCAL_EXECUTION", "RENDER",
    "TRIBUNAL_VERSION_2_MODELS",
]

# Importing app.main builds the deployed app, which reads the settings while tests
# are still being collected. So the developer's .env file and environment are shut
# out here, before any test module is imported. The application is not changed.
Settings.model_config["env_file"] = None
for _name in _VARS:
    os.environ.pop(_name, None)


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


# ---- disposable local PostgreSQL (Docker) ----
# Needs a running Docker daemon and an already pulled image; otherwise the tests
# that use it are skipped. The container listens on 127.0.0.1 only, keeps its data
# in memory, has a random password and is removed afterwards. DATABASE_URL and
# hosted databases are never used.
import json
import secrets
import subprocess
import time

from sqlalchemy import text

POSTGRES_IMAGE = "postgres:17-alpine"


def _docker(*args, timeout=30):
    return subprocess.run(
        ["docker", *args], capture_output=True, text=True, timeout=timeout
    )


@pytest.fixture(scope="session")
def postgres_server():
    """The admin URL of a migrated template database's server."""
    try:
        if _docker("image", "inspect", POSTGRES_IMAGE).returncode != 0:
            pytest.skip(f"Docker is not running or {POSTGRES_IMAGE} is not pulled")
    except (OSError, subprocess.TimeoutExpired):
        pytest.skip("Docker is not available")

    password = secrets.token_hex(16)
    name = f"tribunal-test-{secrets.token_hex(4)}"
    started = _docker(
        "run", "--detach", "--rm", "--pull", "never",
        "--name", name,
        "--publish", "127.0.0.1::5432",
        "--tmpfs", "/var/lib/postgresql/data",
        "--env", f"POSTGRES_PASSWORD={password}",
        POSTGRES_IMAGE, timeout=60,
    )
    assert started.returncode == 0, "the PostgreSQL test container did not start"
    container = started.stdout.strip()
    try:
        port = _docker("port", container, "5432/tcp").stdout.strip().rsplit(":", 1)[1]
        base = f"postgresql+psycopg://postgres:{password}@127.0.0.1:{port}"
        deadline = time.monotonic() + 45
        while True:
            admin = build_engine(f"{base}/postgres")
            try:
                with admin.connect():
                    break
            except Exception:
                assert time.monotonic() < deadline, "PostgreSQL did not become ready"
                time.sleep(0.3)
            finally:
                admin.dispose()
        _admin(base, "CREATE DATABASE template_tribunal")
        template = build_engine(f"{base}/template_tribunal")
        cfg = alembic_config()
        with template.begin() as connection:
            cfg.attributes["connection"] = connection
            command.upgrade(cfg, "head")
        template.dispose()
        yield base
    finally:
        # Remove only what was started above, after checking that it is that
        # container: local port, in-memory data and no volume.
        found = json.loads(_docker("inspect", container).stdout)[0]
        assert found["Name"] == f"/{name}"
        _docker("rm", "--force", container)
        assert [p["HostIp"] for p in found["HostConfig"]["PortBindings"]["5432/tcp"]] == [
            "127.0.0.1"]
        assert list(found["HostConfig"]["Tmpfs"]) == ["/var/lib/postgresql/data"]
        assert not [m for m in found["Mounts"] if m["Type"] != "tmpfs"]


def _admin(base, statement):
    admin = build_engine(f"{base}/postgres")
    with admin.connect().execution_options(isolation_level="AUTOCOMMIT") as connection:
        connection.execute(text(statement))
    admin.dispose()


@pytest.fixture
def pg_url(postgres_server):
    """The URL of a fresh, migrated PostgreSQL database."""
    name = f"t_{secrets.token_hex(6)}"
    _admin(postgres_server, f"CREATE DATABASE {name} TEMPLATE template_tribunal")
    yield f"{postgres_server}/{name}"
    _admin(postgres_server, f"DROP DATABASE {name} WITH (FORCE)")


@pytest.fixture
def pg_engine(pg_url):
    eng = build_engine(pg_url)
    yield eng
    eng.dispose()


@pytest.fixture(params=["sqlite", "postgresql"])
def any_engine(request):
    """Run the test on both databases."""
    return request.getfixturevalue("engine" if request.param == "sqlite" else "pg_engine")
