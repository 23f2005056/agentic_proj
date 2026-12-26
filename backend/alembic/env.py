"""Alembic environment.

The database URL is resolved, in order, from:
1. an already-open connection supplied programmatically
   (``config.attributes["connection"]``, used by the tests),
2. ``-x url=...`` on the command line,
3. the DATABASE_URL setting (environment variable or root .env).

With ENVIRONMENT=production the URL must pass the application's own checks
(verified TLS, not the transaction-mode pooler).

The URL is never logged or written to a file. Nothing here runs at FastAPI startup.
"""

from __future__ import annotations

from alembic import context
from logging.config import fileConfig
from sqlalchemy import pool

from app.config import Settings
from app.db.models import Base  # noqa: F401  (registers all tables)
from app.db.session import DatabaseNotConfiguredError, build_engine, require_database_url

config = context.config
if config.config_file_name is not None:
    fileConfig(config.config_file_name, disable_existing_loggers=False)

target_metadata = Base.metadata


def _resolve_url() -> str:
    url = context.get_x_argument(as_dictionary=True).get("url")
    settings = Settings()
    if settings.environment == "production":
        return require_database_url(settings, url or None)
    if not url:
        secret = settings.database_url
        url = secret.get_secret_value() if secret is not None else None
    if not url:
        raise DatabaseNotConfiguredError(
            "DATABASE_URL is not configured. Set it in the environment or .env, "
            "or pass -x url=<database url>."
        )
    return url


def run_migrations_offline() -> None:
    context.configure(
        url=_resolve_url(),
        target_metadata=target_metadata,
        literal_binds=True,
        dialect_opts={"paramstyle": "named"},
        compare_type=True,
    )
    with context.begin_transaction():
        context.run_migrations()


def run_migrations_online() -> None:
    connection = config.attributes.get("connection")
    if connection is not None:
        _migrate(connection)
        return
    engine = build_engine(_resolve_url())
    try:
        with engine.connect() as connection:
            _migrate(connection)
    finally:
        engine.dispose()


def _migrate(connection) -> None:
    context.configure(connection=connection, target_metadata=target_metadata, compare_type=True)
    with context.begin_transaction():
        context.run_migrations()


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()
