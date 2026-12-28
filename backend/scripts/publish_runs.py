"""Prepare the hosted database of the public site, and copy finished runs into it.

    docker compose -f compose.local.yaml run --rm publish

It asks for the Supabase session pooler address and the database password, shows what
it will do, and waits for "yes". Then it

1. creates or updates the tables (Alembic),
2. copies the newest COMPLETED run of each version, unchanged, with its audit trail,
3. creates a login that can only read, and checks it,
4. writes the two values that Render asks for to a file outside the repository.

The local database is only read. A run that is already there is compared, never changed.
Passwords are not printed. It calls no AI provider.
"""

from __future__ import annotations

import argparse
import getpass
import os
import re
import secrets
import sys
from collections.abc import Mapping
from pathlib import Path
from typing import Any

from alembic import command
from alembic.config import Config
from sqlalchemy import Connection, Engine, func, insert, select, text
from sqlalchemy.engine import URL
from sqlalchemy.exc import DBAPIError

BACKEND = Path(__file__).resolve().parents[1]
if str(BACKEND) not in sys.path:
    sys.path.insert(0, str(BACKEND))

from app.config import Settings  # noqa: E402
from app.db.models import AgentExecution, AuditEvent, CaseRun  # noqa: E402
from app.db.session import build_engine, require_database_url  # noqa: E402

CERTIFICATE = "certs/supabase-root-2021-ca.crt"  # as Render sees it, from backend/
TABLES = (CaseRun.__table__, AgentExecution.__table__, AuditEvent.__table__)
READER = "tribunal_reader"
_ADDRESS = re.compile(
    r"postgres(?:ql)?(?:\+psycopg)?://postgres\.(?P<ref>[a-z0-9]+)(?::.*)?@"
    r"(?P<host>[a-z0-9.-]+\.pooler\.supabase\.com):(?P<port>\d+)/postgres(?:\?.*)?"
)


class PublishError(Exception):
    """The message is safe to show."""


def parse_address(address: str) -> tuple[str, str]:
    """(project ref, host) of a session pooler address. Its password is ignored."""
    match = _ADDRESS.fullmatch(address.strip().strip("\"'"))
    if match is None:
        raise PublishError(
            "That is not a session pooler address. In Supabase choose Connect, then Session "
            "pooler. It looks like "
            "postgresql://postgres.abc:[YOUR-PASSWORD]@aws-1-x.pooler.supabase.com:5432/postgres"
        )
    if match["port"] != "5432":
        raise PublishError("Choose the Session pooler (port 5432), not the Transaction pooler.")
    return match["ref"], match["host"]


def hosted_url(user: str, password: str, host: str, certificate: str, port: int = 5432) -> str:
    return URL.create(
        "postgresql+psycopg", user, password, host, port, "postgres",
        {"sslmode": "verify-full", "sslrootcert": certificate},
    ).render_as_string(hide_password=False)


def checked_engine(url: str) -> Engine:
    """An engine for a URL that passes the checks the public backend itself makes."""
    production = Settings(_env_file=None, environment="production", render=False)
    return build_engine(require_database_url(production, url))


def newest_completed(connection: Connection) -> dict[int, Any]:
    """The newest COMPLETED run of each version: version -> run id."""
    rows = connection.execute(
        select(CaseRun.tribunal_version, CaseRun.id)
        .where(CaseRun.run_status == "COMPLETED")
        .order_by(CaseRun.created_at)
    )
    return {version: run_id for version, run_id in rows}


def _rows(connection: Connection, run_id: Any) -> dict[str, list[dict[str, Any]]]:
    result = {}
    for table in TABLES:
        column = table.c.id if table is CaseRun.__table__ else table.c.run_id
        query = select(table).where(column == run_id).order_by(table.c.id)
        result[table.name] = [dict(row) for row in connection.execute(query).mappings()]
    return result


def copy_run(source: Connection, target: Connection, run_id: Any) -> bool:
    """Copy one run, then compare both sides. False if it was already there."""
    wanted = _rows(source, run_id)
    copied = not _rows(target, run_id)["case_runs"]
    if copied:
        for table in TABLES:
            if wanted[table.name]:
                target.execute(insert(table), wanted[table.name])
        # The copied events keep their ids, so the counter must be moved past them.
        target.execute(text(
            "SELECT setval(pg_get_serial_sequence('audit_events', 'id'), "
            "(SELECT max(id) FROM audit_events))"
        ))
    if _rows(target, run_id) != wanted:
        raise PublishError(f"Run {run_id} differs from the local one. Nothing was changed.")
    return copied


def create_reader(target: Connection, password: str) -> str:
    """A login that can read the three tables and nothing else. Returns its name."""
    taken = set(target.scalars(text("SELECT rolname FROM pg_roles")))
    # A new name instead of a new password: the pooler can go on using an old password.
    name = READER if READER not in taken else f"{READER}_{secrets.token_hex(3)}"
    # Name and password are made here from letters, digits, "_" and "-" only.
    target.exec_driver_sql(f"CREATE ROLE {name} LOGIN PASSWORD '{password}'")
    target.exec_driver_sql(f"GRANT USAGE ON SCHEMA public TO {name}")
    for table in TABLES:
        target.exec_driver_sql(f"GRANT SELECT ON {table.name} TO {name}")
        protected = target.scalar(
            text("SELECT relrowsecurity FROM pg_class WHERE oid = to_regclass(:name)"),
            {"name": f"public.{table.name}"},
        )
        if protected:  # otherwise this login would see no rows
            target.exec_driver_sql(
                f"CREATE POLICY {name}_reads ON {table.name} FOR SELECT TO {name} USING (true)"
            )
    return name


def check_reader(engine: Engine, runs: int) -> None:
    with engine.connect() as connection:
        if connection.scalar(select(func.count()).select_from(CaseRun)) != runs:
            raise PublishError("The read-only login does not see the runs.")
        for table in TABLES:
            for right in ("INSERT", "UPDATE", "DELETE", "TRUNCATE"):
                if connection.scalar(
                    text("SELECT has_table_privilege(:table, :right)"),
                    {"table": table.name, "right": right},
                ):
                    raise PublishError("The read-only login can change data. Do not use it.")


def write_values(path: Path, database_url: str, code: str) -> None:
    # Exclusive: an earlier file is never replaced.
    with open(path, "x", encoding="utf-8", newline="\r\n") as file:
        file.write(
            "Paste these into Render when it asks. Keep the access code: visitors need it.\n"
            "Delete this file when the site works. Never commit it or send it to anyone.\n\n"
            f"DATABASE_URL\n{database_url}\n\nTRIBUNAL_ACCESS_CODE\n{code}\n"
        )


def publish(source: Engine, target: Engine, runs: Mapping[int, Any], password: str) -> str:
    """Tables, runs and reader login. Returns the login's name."""
    config = Config(str(BACKEND / "alembic.ini"))
    with target.begin() as connection:
        config.attributes["connection"] = connection
        command.upgrade(config, "head")
    print("Tables are ready.")
    # One transaction: both runs and the login, or nothing.
    with source.connect() as local, target.begin() as hosted:
        for version, run_id in sorted(runs.items()):
            copied = copy_run(local, hosted, run_id)
            print(f"Version {version}: {run_id} {'copied' if copied else 'was already there'}.")
        return create_reader(hosted, password)


def main() -> int:
    parser = argparse.ArgumentParser(description="Prepare the public site's database.")
    parser.add_argument("--output", type=Path, required=True, help="folder for the values file")
    folder = parser.parse_args().output

    source = build_engine(os.environ["DATABASE_URL"])
    with source.connect() as connection:
        runs = newest_completed(connection)
    if set(runs) != {1, 2}:
        raise PublishError("There must be a COMPLETED run of both versions first.")

    print("Supabase: Connect, Session pooler. Copy the address and leave [YOUR-PASSWORD] in it.")
    ref, host = parse_address(input("Session pooler address: "))
    password = getpass.getpass("Database password (stays invisible while you paste): ").strip()
    if not password:
        raise PublishError("No password was entered.")

    print(f"\nThis will set up the database of Supabase project {ref} and make these runs public")
    print("to everyone who has the access code. Nobody has fact-checked what they say:")
    for version, run_id in sorted(runs.items()):
        print(f"  Version {version}: {run_id}")
    if input('Type "yes" to continue: ').strip().lower() != "yes":
        print("Stopped. Nothing was changed.")
        return 1

    certificate = str(BACKEND / CERTIFICATE)
    target = checked_engine(hosted_url(f"postgres.{ref}", password, host, certificate))
    reader_password = secrets.token_urlsafe(24)
    name = publish(source, target, runs, reader_password)
    with target.connect() as connection:
        total = connection.scalar(select(func.count()).select_from(CaseRun))
    check_reader(
        checked_engine(hosted_url(f"{name}.{ref}", reader_password, host, certificate)), total
    )
    print("The read-only login works and cannot change anything.")

    path = folder / f"Tribunal-Render-Values-{secrets.token_hex(2)}.txt"
    write_values(
        path, hosted_url(f"{name}.{ref}", reader_password, host, CERTIFICATE),
        secrets.token_urlsafe(18),
    )
    print(f"\nDONE. The two values for Render are in your Documents folder: {path.name}")
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except PublishError as problem:
        sys.exit(f"STOPPED: {problem}")
    except DBAPIError as problem:
        # The first line names the cause. The address and password are not in it.
        cause = str(problem.orig).strip().splitlines()[0] if problem.orig else "unknown"
        sys.exit(f"STOPPED: the database refused: {cause}")
    except (EOFError, KeyboardInterrupt):
        sys.exit("\nSTOPPED by you.")
