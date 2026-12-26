"""Engine and session management.

Nothing here connects at import time. Engines are created lazily through
explicit factory functions, and error messages never contain the database URL
or credentials.
"""

from __future__ import annotations

import logging
import ssl
import threading
from collections.abc import Iterator

from fastapi import Request
from sqlalchemy import Engine, create_engine, event, text
from sqlalchemy.engine import URL, make_url
from sqlalchemy.exc import ArgumentError
from sqlalchemy.orm import Session, sessionmaker

from app.config import Settings

logger = logging.getLogger(__name__)

REQUIRED_DRIVERNAME = "postgresql+psycopg"
TRANSACTION_POOLER_PORT = 6543  # Supabase; it does not keep session-level locks
_engine_lock = threading.Lock()


class DatabaseNotConfiguredError(RuntimeError):
    """DATABASE_URL is missing or unusable. The message is always safe to show."""


def build_engine(url: str) -> Engine:
    """Create an engine for an explicit URL without connecting.

    Used directly by tests (SQLite) and by Alembic. PostgreSQL engines get
    pre-ping, a bounded pool and a connect timeout. Parameters are hidden from
    SQLAlchemy error output.
    """
    try:
        parsed = make_url(url)
    except ArgumentError:
        raise DatabaseNotConfiguredError("DATABASE_URL is not a valid database URL.") from None

    kwargs: dict = {"hide_parameters": True}
    if parsed.get_backend_name() == "postgresql":
        kwargs.update(
            pool_pre_ping=True,
            pool_size=5,
            max_overflow=5,
            pool_recycle=1800,
            connect_args={"connect_timeout": 5},
        )
    engine = create_engine(parsed, **kwargs)

    if parsed.get_backend_name() == "sqlite":

        @event.listens_for(engine, "connect")
        def _enable_sqlite_foreign_keys(dbapi_connection, _record):  # pragma: no cover
            dbapi_connection.execute("PRAGMA foreign_keys=ON")

    return engine


def _require_verified_tls(url: URL) -> None:
    """Refuse a production URL that would not verify the server's certificate and name."""
    # A repeated parameter is a tuple here, so it is refused too.
    if url.query.get("sslmode") != "verify-full":
        raise DatabaseNotConfiguredError(
            "In production, DATABASE_URL must set sslmode=verify-full (exactly once)."
        )
    certificate = url.query.get("sslrootcert")
    authorities = 0
    if isinstance(certificate, str):
        context = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
        try:
            context.load_verify_locations(cafile=certificate)
            authorities = context.cert_store_stats()["x509_ca"]
        except (OSError, ValueError):  # missing or unreadable, or not a certificate
            pass
    if not authorities:
        raise DatabaseNotConfiguredError(
            "In production, sslrootcert in DATABASE_URL must be the path of a readable "
            "PEM file with the database's root certificate."
        )
    if url.port == TRANSACTION_POOLER_PORT:
        raise DatabaseNotConfiguredError(
            "DATABASE_URL uses the transaction-mode pooler (port 6543). "
            "Use the session pooler, port 5432."
        )


def require_database_url(settings: Settings, url: str | None = None) -> str:
    """The checked database URL: ``url`` if given (Alembic's -x), else DATABASE_URL."""
    if url is None:
        if settings.database_url is None:
            raise DatabaseNotConfiguredError("DATABASE_URL is not configured.")
        url = settings.database_url.get_secret_value()
    try:
        parsed = make_url(url)
    except ArgumentError:
        raise DatabaseNotConfiguredError("DATABASE_URL is not a valid database URL.") from None
    if parsed.drivername != REQUIRED_DRIVERNAME:
        raise DatabaseNotConfiguredError(
            f"DATABASE_URL must use the '{REQUIRED_DRIVERNAME}://' scheme."
        )
    if settings.environment == "production":
        _require_verified_tls(parsed)
    return url


def create_db_engine(settings: Settings) -> Engine:
    """Create the deployment engine from settings (PostgreSQL via Psycopg 3 only)."""
    return build_engine(require_database_url(settings))


def create_session_factory(engine: Engine) -> sessionmaker[Session]:
    return sessionmaker(bind=engine, expire_on_commit=False)


def get_engine(app) -> Engine:
    """Return the application's engine, creating it lazily on first use."""
    engine = getattr(app.state, "engine", None)
    if engine is None:
        with _engine_lock:
            engine = getattr(app.state, "engine", None)
            if engine is None:
                engine = create_db_engine(app.state.settings)
                app.state.engine = engine
    return engine


def get_session(request: Request) -> Iterator[Session]:
    """FastAPI dependency: one session per request, always closed.

    Raises DatabaseNotConfiguredError when DATABASE_URL is missing. Sessions
    must not be held across long provider calls; open one per unit of work.
    """
    factory = create_session_factory(get_engine(request.app))
    session = factory()
    try:
        yield session
    except Exception:
        session.rollback()
        raise
    finally:
        session.close()


def check_database(engine: Engine | None) -> bool:
    """Truthful availability check. Never raises and never logs the URL."""
    if engine is None:
        return False
    try:
        with engine.connect() as connection:
            connection.execute(text("SELECT 1"))
        return True
    except Exception:
        logger.warning("Database availability check failed.")
        return False


def dispose_engine(app) -> None:
    engine = getattr(app.state, "engine", None)
    if engine is not None:
        engine.dispose()
        app.state.engine = None
