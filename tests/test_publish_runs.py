"""The script that prepares the public site's database. Never a real hosted database."""

import secrets
import sys
from pathlib import Path

import pytest
from sqlalchemy import func, select, text
from sqlalchemy.engine import make_url
from sqlalchemy.exc import DBAPIError

from app.db.models import AuditEvent, CaseRun
from app.db.session import build_engine, create_session_factory
from tribunal_fakes import ALL_ADVOCATES, ALL_JUDGES, seed_run

BACKEND = Path(__file__).resolve().parents[1] / "backend"
sys.path.insert(0, str(BACKEND / "scripts"))
import publish_runs as script  # noqa: E402

HOST = "aws-1-ap-southeast-1.pooler.supabase.com"


@pytest.mark.parametrize("address", [
    f"postgresql://postgres.abc123:[YOUR-PASSWORD]@{HOST}:5432/postgres",
    f"  'postgres://postgres.abc123:p@ss:w@{HOST}:5432/postgres'\n",
    f"postgresql://postgres.abc123@{HOST}:5432/postgres?sslmode=require",
])
def test_a_session_pooler_address_is_read_without_its_password(address):
    assert script.parse_address(address) == ("abc123", HOST)


@pytest.mark.parametrize(("address", "message"), [
    (f"postgresql://postgres.abc:x@{HOST}:6543/postgres", "port 5432"),
    ("postgresql://postgres:SECRET@db.abc.supabase.co:5432/postgres", "session pooler"),
    ("postgresql://postgres.abc:SECRET@evil.example:5432/postgres", "session pooler"),
    ("", "session pooler"),
])
def test_other_addresses_are_refused_without_repeating_them(address, message):
    with pytest.raises(script.PublishError, match=message) as caught:
        script.parse_address(address)
    assert "SECRET" not in str(caught.value)


def test_the_url_keeps_any_password_and_passes_the_production_checks(monkeypatch):
    monkeypatch.chdir(BACKEND)  # where Render starts the backend
    url = script.hosted_url("reader.abc", "p@ss/w%rd#", HOST, script.CERTIFICATE)
    assert make_url(url).password == "p@ss/w%rd#"
    script.checked_engine(url).dispose()


def test_the_values_file_is_never_replaced(tmp_path):
    path = tmp_path / "values.txt"
    script.write_values(path, "URL", "CODE")
    with pytest.raises(FileExistsError):
        script.write_values(path, "OTHER", "OTHER")
    assert "OTHER" not in path.read_text()


def test_only_the_newest_completed_runs_are_copied_and_the_login_only_reads(postgres_server):
    names = [f"p_{secrets.token_hex(6)}" for _ in range(2)]
    engines = []
    for name in names:
        admin = build_engine(f"{postgres_server}/postgres")
        with admin.connect().execution_options(isolation_level="AUTOCOMMIT") as connection:
            connection.execute(text(f"CREATE DATABASE {name} TEMPLATE template_tribunal"))
        admin.dispose()
        engines.append(build_engine(f"{postgres_server}/{name}"))
    source, target = engines
    factory = create_session_factory(source)
    for version in (1, 2):
        for status in ("COMPLETED", "INCOMPLETE", "COMPLETED"):
            run_id = seed_run(factory, status, {**ALL_ADVOCATES, **ALL_JUDGES})
            with factory.begin() as session:
                session.get_one(CaseRun, run_id).tribunal_version = version
                session.add(AuditEvent(run_id=run_id, event_type="RUN_CREATED", event_data={}))
            newest = {**(newest if version == 2 else {}), version: run_id}

    with source.connect() as connection:
        assert script.newest_completed(connection) == newest
    password = secrets.token_urlsafe(12)
    reader = script.publish(source, target, newest, password)
    again = script.publish(source, target, newest, password)  # changes no run
    assert again != reader

    with create_session_factory(target).begin() as session:
        assert set(session.scalars(select(CaseRun.id))) == set(newest.values())
        event = AuditEvent(run_id=newest[1], event_type="RUN_CREATED", event_data={})
        session.add(event)  # the counter was moved past the copied ids
        session.flush()
    url = make_url(f"{postgres_server}/{names[1]}").set(username=reader, password=password)
    engine = build_engine(url.render_as_string(hide_password=False))
    script.check_reader(engine, 2)
    with pytest.raises(DBAPIError), engine.begin() as connection:
        connection.execute(text("DELETE FROM audit_events"))
    engine.dispose()

    # A run that was changed in the hosted database is reported, not overwritten.
    with target.begin() as connection:
        connection.execute(text("UPDATE case_runs SET request_hash = 'changed'"))
    with pytest.raises(script.PublishError, match="differs"):
        script.publish(source, target, newest, password)
    with target.connect() as connection:
        assert connection.scalar(select(func.count()).select_from(CaseRun)) == 2
    for engine in engines:
        engine.dispose()
