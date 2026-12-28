"""Run creation: charge-sheet validation, idempotency and the daily quota
(API_CONTRACT.md §4, §5, §7.3)."""

from __future__ import annotations

import json
import re
import uuid
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import Any

from sqlalchemy import func, select, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, sessionmaker

from app.agents.canonical import CANONICAL_CHARGE_SHEET
from app.agents.prompts import sha256_text
from app.db.models import CaseRun
from app.orchestration.lifecycle import UNFINISHED_STATUSES, add_run_event

MAX_NOTES_LENGTH = 2000
_KEY = re.compile(r"[\x20-\x7e]{1,255}")


class IdempotencyConflictError(Exception):
    """The key was already used with a different request body."""


class DailyLimitReachedError(Exception):
    def __init__(self, limit: int, reset_at: datetime) -> None:
        super().__init__("The daily run limit has been reached.")
        self.limit, self.reset_at = limit, reset_at


class RunAlreadyActiveError(Exception):
    """Another run is unfinished. Only one run may be active at a time."""

    def __init__(self, run_id: uuid.UUID, run_status: str) -> None:
        super().__init__("Another run is active.")
        self.run_id, self.run_status = run_id, run_status


@dataclass(frozen=True)
class RunReference:
    run_id: uuid.UUID
    case_id: str
    run_status: str
    created_at: datetime
    created: bool  # False for an idempotent replay


def is_storable_text(value: str) -> bool:
    """PostgreSQL text and JSONB accept neither NUL nor lone surrogates."""
    return "\x00" not in value and not any("\ud800" <= c <= "\udfff" for c in value)


def charge_sheet_issues(payload: Any) -> list[dict[str, str]]:
    """Every problem with a submitted charge sheet; empty when it is acceptable.

    Submitted values are never repeated in an issue.
    """
    if not isinstance(payload, dict):
        return [{"field": "body", "issue": "Must be a JSON object."}]
    issues = []
    for name, canonical in CANONICAL_CHARGE_SHEET.items():
        if name not in payload:
            issues.append({"field": name, "issue": "Field is required."})
        elif not isinstance(payload[name], str):
            issues.append({"field": name, "issue": "Must be a string."})
        elif payload[name] != canonical:
            issues.append({"field": name, "issue": "Must match the canonical charge sheet."})
    notes = payload.get("notes")
    if notes is not None:
        if not isinstance(notes, str):
            issues.append({"field": "notes", "issue": "Must be a string."})
        elif len(notes) > MAX_NOTES_LENGTH:
            issues.append(
                {"field": "notes", "issue": f"Must be at most {MAX_NOTES_LENGTH} characters."}
            )
        elif not is_storable_text(notes):
            issues.append({"field": "notes", "issue": "Contains unsupported characters."})
    if payload.keys() - CANONICAL_CHARGE_SHEET.keys() - {"notes"}:
        issues.append({"field": "body", "issue": "Unknown fields are not allowed."})
    return issues


def is_valid_idempotency_key(key: str) -> bool:
    return _KEY.fullmatch(key) is not None


def normalise_charge_sheet(payload: dict[str, Any]) -> dict[str, Any]:
    """The stored snapshot: canonical values plus verbatim notes (missing = null)."""
    return {**CANONICAL_CHARGE_SHEET, "notes": payload.get("notes")}


def compute_request_hash(charge_sheet: dict[str, Any], version: int = 1) -> str:
    """Version 1 keeps the hash it had before there were two versions."""
    request = charge_sheet if version == 1 else {**charge_sheet, "tribunal_version": version}
    return sha256_text(
        json.dumps(request, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    )


def create_run(
    session_factory: sessionmaker[Session],
    charge_sheet: dict[str, Any],
    *,
    idempotency_key: str | None,
    daily_limit: int,
    version: int = 1,
) -> RunReference:
    """Create a run, or return the run that already used the key (§5.2).

    ``charge_sheet`` is a normalised, validated charge sheet. The daily limit covers
    both versions together.
    """
    request_hash = compute_request_hash(charge_sheet, version)
    args = (session_factory, charge_sheet, request_hash, idempotency_key, daily_limit, version)
    try:
        return _create(*args)
    except IntegrityError:
        # Last-line safeguard: the key was inserted without our lock. That
        # transaction rolled back, so repeat the lookup.
        if idempotency_key is None:
            raise
    return _create(*args)


def _create(
    session_factory: sessionmaker[Session],
    charge_sheet: dict[str, Any],
    request_hash: str,
    idempotency_key: str | None,
    daily_limit: int,
    version: int,
) -> RunReference:
    with session_factory() as session, session.begin():
        lock_run_starts(session)
        if idempotency_key is not None:
            existing = session.scalars(
                select(CaseRun).where(CaseRun.idempotency_key == idempotency_key)
            ).one_or_none()
            if existing is not None:
                if existing.request_hash != request_hash:
                    raise IdempotencyConflictError
                return _reference(existing, created=False)
        refuse_if_a_run_is_active(session)

        day_start = _utc_day_start(session)
        used = session.scalar(
            select(func.count()).select_from(CaseRun).where(CaseRun.created_at >= day_start)
        )
        if used >= daily_limit:
            raise DailyLimitReachedError(daily_limit, day_start + timedelta(days=1))

        run = CaseRun(
            case_id=charge_sheet["case_id"],
            tribunal_version=version,
            run_status="CREATED",
            charge_sheet_snapshot=charge_sheet,
            idempotency_key=idempotency_key,
            request_hash=request_hash,
        )
        session.add(run)
        session.flush()
        add_run_event(session, run.id, "RUN_CREATED", case_id=run.case_id, tribunal_version=version)
        return _reference(run, created=True)


def _reference(run: CaseRun, *, created: bool) -> RunReference:
    return RunReference(run.id, run.case_id, run.run_status, run.created_at, created)


def _is_postgresql(session: Session) -> bool:
    return session.get_bind().dialect.name == "postgresql"


def refuse_if_a_run_is_active(session: Session) -> None:
    """Raise RunAlreadyActiveError if any run is unfinished. Call it only under
    ``lock_run_starts``; otherwise two requests could both find none."""
    active = session.execute(
        select(CaseRun.id, CaseRun.run_status)
        .where(CaseRun.run_status.in_(UNFINISHED_STATUSES))
        .order_by(CaseRun.created_at, CaseRun.id)
        .limit(1)
    ).one_or_none()
    if active is not None:
        raise RunAlreadyActiveError(*active)


def lock_run_starts(session: Session) -> None:
    """Serialise everything that makes a run active: creation and retries. Take it
    before any row lock. SQLite (tests only) has no advisory locks, so the guarantees
    under concurrency hold on PostgreSQL only."""
    if _is_postgresql(session):
        # READ COMMITTED: statements after the lock must see what the previous
        # holder committed.
        session.connection(execution_options={"isolation_level": "READ COMMITTED"})
        session.execute(text("SELECT pg_advisory_xact_lock(hashtext('tribunal_run_creation'))"))


def _utc_day_start(session: Session) -> datetime:
    """00:00 UTC today, by the clock that also sets ``created_at``."""
    if _is_postgresql(session):
        value = session.scalar(
            text("SELECT date_trunc('day', now() AT TIME ZONE 'UTC') AT TIME ZONE 'UTC'")
        )
        return value.astimezone(timezone.utc)
    return datetime.now(timezone.utc).replace(hour=0, minute=0, second=0, microsecond=0)
