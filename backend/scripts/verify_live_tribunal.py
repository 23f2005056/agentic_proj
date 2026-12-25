"""Stage B of the live OpenRouter verification (ADR-007): all seven agents.

By default this is a DRY RUN: the provider is replaced by a local mock, ``.env`` is
not read and nothing is sent to a provider.

    python backend/scripts/verify_live_tribunal.py

A live run spends credits and needs separate human authorisation. It makes at most
seven calls and repeats none:

    python backend/scripts/verify_live_tribunal.py --live --authorise-calls 7

Both modes need Docker. The run uses the real orchestrator, executor, judge stage,
adapter and migration with a new PostgreSQL container that only this computer can
reach, that keeps its data in memory, and that is removed once the evidence has been
exported. If the export fails after a call was made, the container is kept.

Each call is recorded on disk before it is sent. A file that still says IN_FLIGHT
means that the process ended during the call: the request might have reached the
provider and might be billable. Nothing is ever sent again.

Agents are called one at a time, because concurrent requests can be refused with HTTP
402 when the provider reserves credit for each of them. A waiting agent stays PENDING
and its timeout has not started. So a run does not show that concurrent calls work.

It calls the functions the POST handler calls, but the web application is neither
imported nor started, so no route exists. The call limit applies to one invocation.
It bounds the number of calls, not their price.
"""

from __future__ import annotations

import argparse
import asyncio
import hashlib
import json
import os
import re
import secrets
import subprocess
import sys
import tempfile
import time
import uuid
from collections.abc import Callable, Mapping
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import httpx

sys.path[:0] = [str(Path(__file__).resolve().parents[1]), str(Path(__file__).resolve().parent)]

from sqlalchemy import Engine, select  # noqa: E402
from sqlalchemy.orm import Session, sessionmaker  # noqa: E402
from verify_live_judges import (  # noqa: E402
    DRY_RUN_KEY,
    CallNotAllowed,
    Recorder,
    assess_latency,
    call_record,
    live_settings,
    load_settings,
    migrate,
)

from app.agents.judge_prompts import (  # noqa: E402
    JUDGE_PROMPT_VERSION,
    render_judge_system_message,
    render_judge_user_message,
)
from app.agents.judge_schemas import judge_output_schema, validate_judge_output  # noqa: E402
from app.agents.prompts import (  # noqa: E402
    PROMPT_VERSION,
    compute_input_hash,
    render_system_message,
    render_user_message,
    sha256_text,
)
from app.agents.registry import ADVOCATE_IDS, AGENT_ROLE, ALL_AGENTS, JUDGE_IDS  # noqa: E402
from app.agents.schemas import advocate_output_schema, validate_advocate_output  # noqa: E402
from app.api.views import audit_view, run_view  # noqa: E402
from app.config import Settings  # noqa: E402
from app.db.models import AgentExecution, AuditEvent, CaseRun  # noqa: E402
from app.db.session import build_engine, create_session_factory  # noqa: E402
from app.orchestration.creation import create_run, normalise_charge_sheet  # noqa: E402
from app.orchestration.judge_stage import AdvocateArgument  # noqa: E402
from app.orchestration.lifecycle import UNFINISHED_STATUSES  # noqa: E402
from app.orchestration.orchestrator import Orchestrator  # noqa: E402
from app.orchestration.reconcile import reconcile_interrupted_runs  # noqa: E402
from app.orchestration.tribunal_judges import TribunalJudgeStage  # noqa: E402
from app.providers.openrouter import OpenRouterClient  # noqa: E402

# Written out here, so that a change elsewhere cannot widen what was approved.
MAX_CALLS = 7
MAX_CONCURRENT = 1  # the application itself allows four
APPROVED_ENDPOINT = "https://openrouter.ai/api/v1/chat/completions"
APPROVED_MODEL = "qwen/qwen4-35b-a3b"
APPROVED_TIMEOUT_SECONDS = 120
APPROVED_PROMPT_VERSION = "1.0.0"
ADVOCATE_DIGEST = "sha256:1de553076f9824ade29d35cbfe7584354fb44cdfe6f52121361159298b0d63a7"
JUDGE_DIGEST = "sha256:46a2f52d808b01e733b16990cbf5e6060d1c61e4dc48f76aebbca1b99d0ff884"
UNCERTAIN_CALL = (
    "No response was recorded. The request might have reached the provider and might be "
    "billable. It is never sent again automatically."
)
OMITTED_TEXT = (
    "The detailed provider message was omitted from this export for privacy: it could "
    "identify the account."
)
RETRY_AFTER_TEXT = {
    "NONE": "none received",
    "DELAY_SECONDS": "a valid delay in seconds, whose number is not kept",
    "REJECTED": "not a valid delay or date, so not kept",
}
PROVIDER_PREFERENCES = {"require_parameters": True, "allow_fallbacks": False}
REQUEST_FIELDS = {"model", "messages", "stream", "response_format", "provider"}

AGENT_IDS = ADVOCATE_IDS + JUDGE_IDS
POSTGRES_IMAGE = "postgres:17-alpine"
DATA_DIRECTORY = "/var/lib/postgresql/data"


def say(text: str) -> None:
    """Print if possible. A console problem must never affect the run or the cleanup."""
    try:
        try:
            print(text, flush=True)
        except UnicodeEncodeError:
            print(text.encode("ascii", "backslashreplace").decode("ascii"), flush=True)
    except Exception:
        pass


# ---- approved prompts ----


def _digest(value: dict[str, Any]) -> str:
    text = json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    return "sha256:" + hashlib.sha256(text.encode("utf-8")).hexdigest()


def prompt_digests() -> dict[str, str]:
    """The digests of both prompt sets, as the approved ones were computed.

    The judge digest covers a user message rendered with this fixed sample text.
    """
    sample = tuple(
        AdvocateArgument(agent_id, uuid.UUID(int=number), 1, {
            "agent_id": agent_id,
            "position": f"Sample position of {agent_id}.",
            "supporting_arguments": ["Sample one.", "Sample two.", "Sample three."],
            "strongest_point_against": "Sample objection.",
            "response_to_opposing_point": "Sample response.",
            "doubt": "Sample doubt: a < b > c, “é”.",
            "closing": "Sample closing.",
        })
        for number, agent_id in enumerate(ADVOCATE_IDS, 1)
    )
    return {
        "advocates": _digest({
            "system_messages": {a: render_system_message(a) for a in ADVOCATE_IDS},
            "user_message": render_user_message(),
        }),
        "judges": _digest({
            "system": {j: render_judge_system_message(j) for j in JUDGE_IDS},
            "user": render_judge_user_message(sample),
        }),
    }


def require_approved_prompts() -> None:
    if (PROMPT_VERSION, JUDGE_PROMPT_VERSION) != (APPROVED_PROMPT_VERSION,) * 2 or (
        prompt_digests() != {"advocates": ADVOCATE_DIGEST, "judges": JUDGE_DIGEST}
    ):
        raise SystemExit("The prompts are not the approved version. No call was made.")


# ---- the network guard ----


class TribunalTransport(httpx.AsyncBaseTransport):
    """Allows each agent one call to the approved endpoint, seven in all.

    Every check and the count happen before the first ``await``, so concurrent
    requests cannot slip past together. A call is counted before it is sent, so a
    failed or timed-out call also uses the budget. Request headers are never read, and
    ``Retry-After`` is the only response header recorded.
    ``on_start`` runs before a call is sent; if it raises, the call is not sent.
    ``on_end`` runs when a call ends, with or without a response, and must not raise.
    """

    def __init__(
        self, inner: httpx.AsyncBaseTransport,
        on_start: Callable[[dict[str, Any]], None], on_end: Callable[[dict[str, Any]], None],
    ) -> None:
        self._inner, self._on_start, self._on_end = inner, on_start, on_end
        self._started = time.monotonic()
        self.calls: dict[str, dict[str, Any]] = {}
        self.refused: list[str] = []
        self.in_flight = self.most_in_flight = 0

    def _refuse(self, reason: str) -> None:
        self.refused.append(reason)
        raise CallNotAllowed(reason)

    def _admit(self, request: httpx.Request) -> dict[str, Any]:
        if request.method != "POST" or str(request.url) != APPROVED_ENDPOINT:
            self._refuse("Only the chat completions endpoint may be called.")
        if len(self.calls) >= MAX_CALLS:
            self._refuse("The call limit has been reached.")
        try:
            sent = json.loads(request.content)
            output_format = sent["response_format"]
            agent_id = output_format["json_schema"]["schema"]["properties"]["agent_id"]["enum"][0]
            approved = (
                set(sent) == REQUEST_FIELDS
                and sent["model"] == APPROVED_MODEL
                and sent["provider"] == PROVIDER_PREFERENCES
                and sent["stream"] is False
                and output_format["type"] == "json_schema"
                and output_format["json_schema"]["strict"] is True
                and [m["role"] for m in sent["messages"]] == ["system", "user"]
                and agent_id in AGENT_IDS
            )
        except (ValueError, KeyError, TypeError, IndexError):
            approved = False
        if not approved:
            self._refuse("The request does not have the approved form.")
        if agent_id in self.calls:
            self._refuse("Each agent may be called only once.")
        if agent_id in JUDGE_IDS and not all(
            self.calls.get(a, {}).get("http_status") == 200 for a in ADVOCATE_IDS
        ):
            self._refuse("A judge needs four answered advocate calls.")
        call = {
            "number": len(self.calls) + 1, "agent": agent_id, "sent": sent,
            "status": "IN_FLIGHT", "failure": None,
            "http_status": None, "retry_after": None, "body": None, "unparsed_text": None,
            "latency_seconds": None, "started_after_seconds": self._elapsed(),
            "started_at": datetime.now(timezone.utc).isoformat(),
        }
        self.calls[agent_id] = call
        try:
            self._on_start(call)
        except Exception:
            del self.calls[agent_id]  # nothing was sent
            self._refuse("The call could not be recorded first, so it was not sent.")
        return call

    def _elapsed(self) -> float:
        return round(time.monotonic() - self._started, 2)

    async def handle_async_request(self, request: httpx.Request) -> httpx.Response:
        call = self._admit(request)
        self.in_flight += 1
        self.most_in_flight = max(self.most_in_flight, self.in_flight)
        started = time.monotonic()
        try:
            try:
                response = await self._inner.handle_async_request(request)
                try:
                    content = await response.aread()
                finally:
                    await response.aclose()
            finally:
                self.in_flight -= 1
                call["latency_seconds"] = round(time.monotonic() - started, 2)
            call["http_status"], call["status"] = response.status_code, "RESPONSE_RECEIVED"
            call["retry_after"] = response.headers.get("retry-after")
            try:
                call["body"] = json.loads(content)
            except ValueError:
                call["unparsed_text"] = content[:2000].decode("utf-8", "replace")
        except BaseException as exc:
            call["failure"] = type(exc).__name__
            raise
        finally:
            if call["status"] == "IN_FLIGHT":
                call["status"] = "NO_RESPONSE"  # timed out, cancelled or disconnected
            self._on_end(call)
        if is_error_answer(call) and isinstance(call["body"], dict):
            content = json.dumps(rebuilt_error_answer(call["body"])).encode("ascii")
        # The body is already decoded, so encoding headers are not passed on.
        kept = {k: v for k, v in response.headers.items() if k in ("content-type", "retry-after")}
        return httpx.Response(response.status_code, headers=kept, content=content)

    async def aclose(self) -> None:
        await self._inner.aclose()


# ---- provider errors ----

# Nothing the provider wrote freely in an error is kept: a company name or a plain
# account number cannot be recognised reliably, whichever field it is in. Kept are
# only an HTTP-like code, a date of a fixed form, and field names from this list.
KNOWN_METADATA_FIELDS = frozenset({
    "error_type", "flagged_input", "headers", "is_byok", "model_slug", "previous_errors",
    "provider_code", "provider_name", "raw", "reasons", "retry_after_seconds",
    "Retry-After", "X-RateLimit-Limit", "X-RateLimit-Remaining", "X-RateLimit-Reset",
})
OTHER_FIELD = "(other field)"
LONGEST_RETRY_DELAY = 7 * 24 * 3600
HTTP_DATE = "%a, %d %b %Y %H:%M:%S GMT"


def _errors_of(body: Any) -> tuple[Any, list[Any]]:
    """The error of an answer, and the error of each choice (None without one)."""
    if not isinstance(body, dict):
        return None, []
    choices = body.get("choices")
    return body.get("error"), [
        choice.get("error") if isinstance(choice, dict) else None
        for choice in (choices if isinstance(choices, list) else [])]


def is_error_answer(call: dict[str, Any]) -> bool:
    """Whether an answer arrived that is not an ordinary completion.

    The application reads only the first choice, so an error in a later one does not
    make a valid result an error. Nothing of a later choice is kept anywhere.
    """
    error, of_choices = _errors_of(call["body"])
    return call["http_status"] is not None and (
        not 200 <= call["http_status"] < 300
        or not isinstance(call["body"], dict)
        or bool(error or (of_choices and of_choices[0]))
    )


def safe_error_code(code: Any) -> int | None:
    """An HTTP-like number, or nothing: any other code could be an identifier."""
    is_number = isinstance(code, int) and not isinstance(code, bool)
    return code if is_number and 100 <= code <= 599 else None


def describe_retry_after(value: str | None) -> tuple[str, str | None]:
    """The kind of a Retry-After value, and the value itself only if it is a date.

    A delay in seconds could also be a short account number, so its number is not kept.
    """
    if value is None:
        return "NONE", None
    if re.fullmatch(r"[0-9]{1,6}", value) and int(value) <= LONGEST_RETRY_DELAY:
        return "DELAY_SECONDS", None
    try:
        # Written out again, so that nothing but the date itself can be in the value.
        if datetime.strptime(value, HTTP_DATE).strftime(HTTP_DATE) == value:
            return "HTTP_DATE", value
    except ValueError:
        pass
    return "REJECTED", None


def _metadata_fields(metadata: Any) -> list[str]:
    """Known names, also one level down. An unknown name could be an identifier."""
    if not isinstance(metadata, dict):
        return []
    names = set()
    for name, inner in metadata.items():
        shown = name if name in KNOWN_METADATA_FIELDS else OTHER_FIELD
        names.add(shown)
        for below in inner if isinstance(inner, dict) else ():
            names.add(f"{shown}.{below if below in KNOWN_METADATA_FIELDS else OTHER_FIELD}")
    return sorted(names)


def _has_provider_text(call: dict[str, Any]) -> bool:
    """Whether the answer held any text, or a message of any type, that is not kept."""
    if call["unparsed_text"]:
        return True
    waiting: list[tuple[str | None, Any]] = [(None, call["body"])]
    while waiting:
        name, value = waiting.pop()
        if isinstance(value, dict):
            waiting += value.items()
        elif isinstance(value, list):
            waiting += [(name, item) for item in value]
        elif value and isinstance(value, str):
            return True
        elif value is not None and name in ("message", "detail", "raw"):
            return True
    return False


def error_details(call: dict[str, Any]) -> dict[str, Any]:
    """What is kept of an error answer. It is for the reader; nothing acts on it."""
    error, of_choices = _errors_of(call["body"])
    errors = [e for e in (error, *of_choices) if isinstance(e, dict)]
    codes = [safe_error_code(e.get("code")) for e in errors]
    kind, date = describe_retry_after(call["retry_after"])
    return {
        "http_status": call["http_status"],
        "error_code": next((code for code in codes if code is not None), None),
        "retry_after_kind": kind,
        "retry_after_date": date,
        "metadata_fields": sorted({
            name for e in errors for name in _metadata_fields(e.get("metadata"))}),
        "provider_text_omitted": _has_provider_text(call),
    }


def rebuilt_error_answer(body: dict[str, Any]) -> dict[str, Any]:
    """An error answer as the application gets it: only what classifies the failure.

    The application can copy names, text and codes from an answer into its records,
    which are exported. So the answer is built again from a safe code and the message,
    which the application reads but never stores. All metadata is left out.
    """
    def rebuilt(error: Any) -> dict[str, Any]:
        fields = error if isinstance(error, dict) else {}
        return {"code": safe_error_code(fields.get("code")), "message": fields.get("message")}

    error, of_choices = _errors_of(body)
    answer: dict[str, Any] = {}
    if error:
        answer["error"] = rebuilt(error)
    if of_choices and of_choices[0]:
        answer["choices"] = [{"error": rebuilt(of_choices[0])}]
    return answer


async def dry_run_reply(request: httpx.Request) -> httpx.Response:
    """The local mock used by the dry run only. A live run never reaches it."""
    body = json.loads(request.content)
    schema = body["response_format"]["json_schema"]["schema"]
    agent_id = schema["properties"]["agent_id"]["enum"][0]
    text = f"DRY RUN placeholder of {agent_id}."
    if agent_id in ADVOCATE_IDS:
        output = {
            "agent_id": agent_id,
            "position": text,
            "supporting_arguments": [f"{text} One.", f"{text} Two.", f"{text} Three."],
            "strongest_point_against": text,
            "response_to_opposing_point": text,
            "doubt": text,
            "closing": text,
        }
    else:
        output = {
            "agent_id": agent_id,
            "verdict": "NOT JUSTIFIED",
            "main_principle": f"{text} Not a judgment.",
            "reasons": [f"{text} One.", f"{text} Two."],
            "strongest_objection": text,
            "response_to_objection": text,
            "doubt": text,
        }
    await asyncio.sleep(0.05)  # long enough for the calls of a stage to overlap
    return httpx.Response(200, json={
        "id": f"dry-run-{agent_id}", "model": body["model"], "provider": "dry-run-mock",
        "choices": [{"finish_reason": "stop", "message": {"content": json.dumps(output)}}],
        "usage": {"prompt_tokens": 0, "completion_tokens": 0, "total_tokens": 0},
    })


# ---- the disposable database ----


class DatabaseError(RuntimeError):
    """The container is not usable or not safe to remove. The message is safe to show."""


def _docker(*arguments: str, timeout: int = 30, env: Mapping[str, str] | None = None):
    return subprocess.run(
        ["docker", *arguments], capture_output=True, text=True, timeout=timeout, env=env
    )


class DisposablePostgres:
    """One new container. Nothing here names or lists any other container."""

    def __init__(self, docker: Callable[..., Any] = _docker) -> None:
        self._docker = docker
        self.name = f"tribunal-stage-b-{secrets.token_hex(6)}"
        self.password = secrets.token_hex(24)
        self.container_id: str | None = None
        self.may_exist = False

    def start(self) -> str:
        """Start the container, apply the real migration and return its URL."""
        try:
            if self._docker("image", "inspect", POSTGRES_IMAGE).returncode != 0:
                raise DatabaseError(f"Docker is not running or {POSTGRES_IMAGE} is not pulled.")
        except (OSError, subprocess.TimeoutExpired):
            raise DatabaseError("Docker is not available.") from None
        try:
            self._create()
            self._require_isolated()
            url = self._wait_until_ready()
            engine = build_engine(url)
            try:
                migrate(engine)
            finally:
                engine.dispose()
            return url
        except BaseException:
            self.remove()  # nothing has been stored yet
            raise

    def _create(self) -> None:
        self.may_exist = True  # until Docker gives the id or says that there is none
        try:
            # The password is passed through the environment, not the command line.
            started = self._docker(
                "run", "--detach", "--rm", "--pull", "never", "--name", self.name,
                "--publish", "127.0.0.1::5432", "--tmpfs", DATA_DIRECTORY,
                "--env", "POSTGRES_PASSWORD", POSTGRES_IMAGE,
                timeout=60, env={**os.environ, "POSTGRES_PASSWORD": self.password},
            )
            created = started.stdout.strip() if started.returncode == 0 else ""
        except subprocess.TimeoutExpired:
            created = ""
        if re.fullmatch(r"[0-9a-f]{64}", created):
            self.container_id = created
            return
        # It may exist all the same. The random name can only be this container's.
        found = self._docker("inspect", "--type", "container", "--format", "{{.Id}}", self.name)
        if found.returncode == 0:
            self.container_id = found.stdout.strip()
        elif "no such" in found.stderr.lower():
            self.may_exist = False
        raise DatabaseError("The PostgreSQL container did not start.")

    def _inspect(self) -> dict[str, Any] | None:
        """The container's details, or None if it certainly no longer exists."""
        result = self._docker("inspect", "--type", "container", self.container_id)
        if result.returncode == 0:
            return json.loads(result.stdout)[0]
        if "no such" in result.stderr.lower():
            return None
        raise DatabaseError("Docker could not inspect the container.")

    def _require_isolated(self) -> None:
        details = self._inspect() or {}
        host = details.get("HostConfig", {})
        bindings = host.get("PortBindings") or {}
        if not (
            details.get("Id") == self.container_id
            and details.get("Name") == f"/{self.name}"
            and list(bindings) == ["5432/tcp"]
            and [b["HostIp"] for b in bindings["5432/tcp"]] == ["127.0.0.1"]
            and list(host.get("Tmpfs") or {}) == [DATA_DIRECTORY]
            and not [m for m in details.get("Mounts", []) if m["Type"] != "tmpfs"]
        ):
            raise DatabaseError("The PostgreSQL container is not isolated as required.")

    def _wait_until_ready(self) -> str:
        port = self._docker("port", self.container_id, "5432/tcp").stdout.strip().rsplit(":", 1)[-1]
        url = f"postgresql+psycopg://postgres:{self.password}@127.0.0.1:{port}/postgres"
        deadline = time.monotonic() + 45
        while True:
            engine = build_engine(url)
            try:
                with engine.connect():
                    return url
            except Exception:
                if time.monotonic() > deadline:
                    raise DatabaseError("PostgreSQL did not become ready.") from None
                time.sleep(0.3)
            finally:
                engine.dispose()

    def remove(self) -> None:
        """Remove this container by its full id, after checking that it is this one."""
        if self.container_id is None:
            return
        details = self._inspect()
        if details is not None:
            if (details["Id"], details["Name"]) != (self.container_id, f"/{self.name}"):
                raise DatabaseError("The container is not the one that was started.")
            self._docker("rm", "--force", self.container_id)
            if self._inspect() is not None:
                raise DatabaseError("The container could not be removed.")
        self.container_id, self.may_exist = None, False

    def state(self) -> str:
        """RUNNING, STOPPED, MISSING or UNKNOWN, as Docker reports it for this id."""
        if self.container_id is None:
            return "MISSING"
        try:
            details = self._inspect()
            if details is None:
                return "MISSING"
            if details["Id"] != self.container_id:
                return "UNKNOWN"
            return "RUNNING" if details["State"]["Running"] is True else "STOPPED"
        except (DatabaseError, OSError, ValueError, KeyError, subprocess.TimeoutExpired):
            return "UNKNOWN"


# ---- evidence ----


class Evidence(Recorder):
    """Adds secrets known only later, text files, and files that survive a crash."""

    def __init__(self, directory: Path, secret: str) -> None:
        super().__init__(directory, secret)
        self._more: list[str] = []

    def hide(self, secret: str) -> None:
        self._more.append(secret)

    def redact(self, value: Any) -> Any:
        if isinstance(value, str):
            for secret in self._more:
                value = value.replace(secret, "[REDACTED]")
        return super().redact(value)

    def save(self, name: str, data: dict[str, Any]) -> None:
        data = self.redact(data)
        try:
            content = json.dumps(data, indent=2, ensure_ascii=False).encode("utf-8")
        except UnicodeEncodeError:  # a lone surrogate: keep it as a JSON escape
            content = json.dumps(data, indent=2).encode("ascii")
        self._write(name, content)

    def save_text(self, name: str, text: str) -> None:
        self._write(name, self.redact(text).encode("utf-8", "backslashreplace"))

    def _write(self, name: str, content: bytes) -> None:
        """On disk when this returns; an existing file is replaced in one step."""
        partial = self.directory / f"{name}.partial"
        with open(partial, "wb") as file:
            file.write(content)
            file.flush()
            os.fsync(file.fileno())
        for wait in (0.02, 0.05, 0.1, 0.2, None):
            try:
                os.replace(partial, self.directory / name)
                return
            except PermissionError:  # Windows: another program is reading the old file
                if wait is None:
                    raise
                time.sleep(wait)

    def save_and_check(self, name: str, data: dict[str, Any]) -> None:
        """Save, then read the file back and compare it with the data."""
        self.save(name, data)
        written = json.loads((self.directory / name).read_text(encoding="utf-8"))
        if written != json.loads(json.dumps(self.redact(data))):
            raise OSError(f"{name} was not written correctly.")


def _plain(value: Any) -> Any:
    if isinstance(value, datetime):
        return value.isoformat()
    return str(value) if isinstance(value, uuid.UUID) else value


def _row(record: Any) -> dict[str, Any]:
    return {c.key: _plain(getattr(record, c.key)) for c in record.__table__.columns}


def read_records(factory: sessionmaker[Session], run_id: uuid.UUID) -> dict[str, Any]:
    """Every record of the run, and what the read API would return for it."""
    with factory() as session:
        run = run_view(session, run_id)
    with factory() as session:
        audit = audit_view(session, run_id, 1000, 0)
    with factory() as session:
        stored = {
            "run": _row(session.get_one(CaseRun, run_id)),
            "executions": [_row(r) for r in session.scalars(
                select(AgentExecution).where(AgentExecution.run_id == run_id)
                .order_by(AgentExecution.agent_id, AgentExecution.attempt_number))],
            "events": [_row(r) for r in session.scalars(
                select(AuditEvent).where(AuditEvent.run_id == run_id).order_by(AuditEvent.id))],
        }
    if not len(audit["events"]) == audit["total"] == len(stored["events"]):
        raise OSError("The audit trail was not read completely.")
    return {"run_view": run, "audit_view": audit, **stored}


# ---- checks ----


def _parsed(call: dict[str, Any]) -> Any:
    try:
        return json.loads(call["record"]["content"])
    except (TypeError, ValueError):
        return None


def _is_valid(output: Any, agent_id: str) -> bool:
    validate = validate_judge_output if agent_id in JUDGE_IDS else validate_advocate_output
    try:
        return validate(output, agent_id) == output
    except Exception:
        return False


def check_agent(
    agent_id: str, call: dict[str, Any] | None, data: dict[str, Any], user_message: str | None
) -> dict[str, bool]:
    """``user_message`` is the expected one, rendered here and not read from the run."""
    rows = [r for r in data["executions"] if r["agent_id"] == agent_id]
    checks = {"exactly_one_attempt": [r["attempt_number"] for r in rows] == [1],
              "one_call": call is not None}
    if not all(checks.values()):
        return checks
    row, record = rows[0], call["record"]
    judge = agent_id in JUDGE_IDS
    system = (render_judge_system_message if judge else render_system_message)(agent_id)
    schema = (judge_output_schema if judge else advocate_output_schema)(agent_id)
    messages = [m["content"] for m in call["sent"]["messages"]]
    snapshot = row["input_snapshot"]
    events = [e for e in data["events"] if e["execution_id"] == row["id"]]
    last = events[-1]["event_data"] if events else {}
    return {
        **checks,
        "completed": row["execution_status"] == "COMPLETED",
        "role_is_correct": row["agent_role"] == AGENT_ROLE[agent_id],
        "prompt_version_is_approved":
            row["prompt_version"] == snapshot["prompt_version"] == APPROVED_PROMPT_VERSION,
        "own_system_message_sent": messages[0] == system,
        "expected_user_message_sent": messages[1] == user_message,
        "own_strict_schema_sent":
            call["sent"]["response_format"]["json_schema"]["schema"] == schema,
        "sent_input_equals_stored_input":
            messages == [snapshot["system_message"], snapshot["user_message"]]
            and snapshot["output_schema"] == schema
            and row["input_hash"] == compute_input_hash(*messages, schema),
        "http_status_200": record["http_status"] == 200,
        "finished_normally": record["finish_reason"] == "stop",
        # OpenRouter may answer with a dated version of the requested model.
        "served_model_matches": str(record["served_model"]).startswith(APPROVED_MODEL),
        "upstream_provider_recorded": record["upstream_provider"] is not None
            and last.get("served_provider") == record["upstream_provider"],
        "output_is_valid": _is_valid(row["validated_output"], agent_id),
        "stored_output_equals_response": row["raw_output"] == record["content"]
            and row["validated_output"] is not None
            and row["validated_output"] == _parsed(call)
            and row["output_hash"] == sha256_text(row["raw_output"]),
        "events_are_complete": [e["event_type"] for e in events] == [
            "EXECUTION_STARTED", "VALIDATION_PASSED", "EXECUTION_COMPLETED"],
    }


def expected_judge_message(data: dict[str, Any]) -> str | None:
    """The judges' user message, rebuilt from this run's stored advocate outputs."""
    rows = {r["agent_id"]: r for r in data["executions"] if r["execution_status"] == "COMPLETED"}
    if not set(ADVOCATE_IDS) <= set(rows):
        return None
    return render_judge_user_message(tuple(
        AdvocateArgument(a, uuid.UUID(rows[a]["id"]), 1, rows[a]["validated_output"])
        for a in ADVOCATE_IDS
    ))


def _keys(node: Any, skip: tuple[str, ...] = ()) -> set[str]:
    if isinstance(node, dict):
        return {k for k in node if k not in skip}.union(
            *(_keys(v, skip) for k, v in node.items() if k not in skip))
    return set().union(*(_keys(v, skip) for v in node)) if isinstance(node, list) else set()


def check_run(transport: TribunalTransport, data: dict[str, Any]) -> dict[str, bool]:
    calls, events = transport.calls, data["events"]
    kinds = [e["event_type"] for e in events]
    rows = {r["agent_id"]: r for r in data["executions"]}
    users = [calls[j]["sent"]["messages"][1]["content"] for j in JUDGE_IDS if j in calls]
    systems = {c["sent"]["messages"][0]["content"] for c in calls.values()}
    changes = [(e["event_data"]["from"], e["event_data"]["to"])
               for e in events if e["event_type"] == "RUN_STATUS_CHANGED"]
    views = [data["run_view"], data["audit_view"]]
    # The verdict of one judge belongs inside that judge's own output and schema.
    outside = _keys(views, skip=("validated_output", "output_schema"))
    judges_begin = min((rows[j]["started_at"] or "" for j in JUDGE_IDS if j in rows), default="")
    advocates_end = max((rows[a]["completed_at"] or "~" for a in ADVOCATE_IDS if a in rows),
                        default="~")
    return {
        "seven_calls_one_per_agent": set(calls) == set(AGENT_IDS),
        "no_call_was_refused": not transport.refused,
        "one_call_at_a_time": transport.most_in_flight == MAX_CONCURRENT,
        "seven_different_system_messages": len(systems) == len(AGENT_IDS),
        "judge_user_messages_byte_identical":
            len(users) == len(JUDGE_IDS) and len({u.encode("utf-8") for u in users}) == 1,
        "judges_started_after_every_advocate": judges_begin > advocates_end,
        "run_is_completed": data["run"]["run_status"] == "COMPLETED",
        "run_moved_through_every_stage": changes == [
            ("CREATED", "ADVOCATES_RUNNING"), ("ADVOCATES_RUNNING", "JUDGES_RUNNING"),
            ("JUDGES_RUNNING", "COMPLETED")],
        "audit_trail_is_complete": sorted(kinds) == sorted(
            ["RUN_CREATED"] + ["RUN_STATUS_CHANGED"] * 3
            + ["EXECUTION_STARTED", "VALIDATION_PASSED", "EXECUTION_COMPLETED"] * len(AGENT_IDS))
            and kinds[0] == "RUN_CREATED" and kinds[-1] == "RUN_STATUS_CHANGED",
        "no_combined_verdict": not [k for k in outside if re.search(
            r"verdict|majority|combined|aggregate|winner|consensus", k, re.IGNORECASE)],
        "read_views_hide_private_text":
            not _keys(views) & {"raw_output", "system_message", "user_message"},
    }


def assess(transport: TribunalTransport, data: dict[str, Any] | None) -> dict[str, Any]:
    """Technical checks only. No verdict is expected, compared or preferred.

    Without database records no check can be made, so none passes.
    """
    judge_message = expected_judge_message(data) if data else None
    rows = {r["agent_id"]: r for r in data["executions"]} if data else {}
    agents = []
    for agent_id in AGENT_IDS:
        call, row = transport.calls.get(agent_id), rows.get(agent_id)
        checks = check_agent(
            agent_id, call, data, judge_message if agent_id in JUDGE_IDS else render_user_message()
        ) if data else {"database_records_available": False}
        entry = {
            "agent": agent_id,
            "database_record":
                "PRESENT" if row else "NOT_CREATED" if data else "UNAVAILABLE",
            "passed": all(checks.values()),
            "checks": checks,
            "execution_status": row and row["execution_status"],
            "error_code": row and row["error_code"],
            "safe_error_message": row and row["safe_error_message"],
        }
        if call is not None:
            entry["call"] = {k: v for k, v in call["record"].items() if k != "content"}
            entry["latency_assessment"] = assess_latency(call["latency_seconds"])
        agents.append(entry)
    checks = check_run(transport, data) if data else {"database_records_available": False}
    return {"checks": checks, "agents": agents}


# ---- the run ----


async def _drive(
    factory: sessionmaker[Session], settings: Settings, transport: TribunalTransport,
    run_id: uuid.UUID,
) -> None:
    """What the POST handler does after creating a run, then wait for the end."""
    async with OpenRouterClient.from_settings(settings, transport=transport) as client:
        orchestrator = Orchestrator(
            factory, client, judge_stage=TribunalJudgeStage(),
            model_id=settings.tribunal_model_id, max_concurrent=MAX_CONCURRENT)
        try:
            await orchestrator.dispatch_run(run_id)
            await orchestrator.wait_idle()
        finally:
            await orchestrator.shutdown()


def new_report(settings: Settings, mode: str) -> dict[str, Any]:
    return {
        "mode": mode, "status": "running",
        # ``passed`` is set only after the cleanup, so an unfinished report never passes.
        "passed": False, "checks_passed": False,
        "run_id": None, "run_status": None,
        "calls_made": 0, "call_limit": MAX_CALLS, "calls": {}, "calls_refused": [],
        "max_concurrent": MAX_CONCURRENT, "most_calls_in_flight": 0,
        "timeout_seconds": settings.tribunal_agent_timeout_seconds,
        "prompt_digests": prompt_digests(), "problems": [],
        "database_records": "NOT_EXPORTED", "exported_files": [],
        "container": None, "container_id": None, "container_status": "IN_USE",
        "total_reported_cost": None, "checks": {}, "agents": [],
    }


class CallLog:
    """Keeps one file per call and the report current. Nothing here may disturb a run."""

    def __init__(self, evidence: Evidence, report: dict[str, Any]) -> None:
        self._evidence, self._report = evidence, report

    def problem(self, action: str, exc: BaseException) -> None:
        # The type only: an exception's text is not checked for private details.
        self._report["problems"].append(f"{action}: {type(exc).__name__}")

    def _record(self, call: dict[str, Any]) -> dict[str, Any]:
        record = call_record(call)
        del record["judge"]
        # Replaced by error_details: both can hold text written by the provider.
        del record["provider_error"], record["unparsed_text"]
        record["error_details"] = None
        if is_error_answer(call):
            for name in ("served_model", "upstream_provider", "generation_id", "finish_reason",
                         "content"):
                record[name] = None
            record["tokens"] = dict.fromkeys(record["tokens"])
            record["error_details"] = error_details(call)
        uncertain = call["status"] != "RESPONSE_RECEIVED"
        return {
            "agent": call["agent"],
            "call_status": call["status"],
            "provider_outcome": "UNKNOWN" if uncertain else "ANSWERED",
            "failure": call["failure"],
            "note": UNCERTAIN_CALL if uncertain else None,
            "started_at": call["started_at"],
            "started_after_seconds": call["started_after_seconds"],
            **record,
        }

    def _save_report(self, call: dict[str, Any]) -> None:
        self._report["calls"][call["agent"]] = call["status"]
        self._report["calls_made"] = len(self._report["calls"])
        try:
            self._evidence.save("report.json", self._report)
        except Exception as exc:
            self.problem("updating report.json", exc)

    def started(self, call: dict[str, Any]) -> None:
        """Raises if the intent cannot be stored: the call is then not sent."""
        call["record"] = self._record(call)
        self._evidence.save(f"call-{call['agent']}.json", call["record"])
        self._save_report(call)

    def ended(self, call: dict[str, Any]) -> None:
        """Save first, then print. Never raises, so the application gets the response."""
        name = f"call-{call['agent']}.json"
        try:
            call["record"] = self._record(call)
            self._evidence.save(name, call["record"])
        except Exception as exc:
            # The response still goes to the database, which is exported later.
            self.problem(f"saving {name}", exc)
        self._save_report(call)
        record = call["record"]
        say(self._evidence.redact(
            f"{call['agent']}: {call['status']}, HTTP {record['http_status']}, "
            f"{record['latency_seconds']} s, {record['upstream_provider']}, "
            f"{record['tokens']['total']} tokens"))


def verify(
    settings: Settings, transport: TribunalTransport, engine: Engine, *,
    report: dict[str, Any], log: CallLog, evidence: Evidence,
) -> dict[str, Any] | None:
    """Execute one run, read it back and save it. Returns the database records, or
    None if they could not be read. Failures are reported in ``report``."""
    factory = create_session_factory(engine)
    run_id = create_run(
        factory, normalise_charge_sheet({}), idempotency_key=None, daily_limit=1).run_id
    report["run_id"] = str(run_id)
    try:
        asyncio.run(_drive(factory, settings, transport, run_id))
        report["status"] = "finished"
    except (Exception, KeyboardInterrupt) as exc:
        report["status"] = f"aborted: {type(exc).__name__}"

    try:
        with factory() as session:
            unfinished = session.get_one(CaseRun, run_id).run_status in UNFINISHED_STATUSES
        if unfinished:  # as after a restart: nothing is sent again
            reconcile_interrupted_runs(factory)
    except Exception as exc:
        log.problem("reconciliation", exc)
    try:
        data = read_records(factory, run_id)
    except Exception as exc:
        log.problem("reading the database", exc)
        return None
    report["run_status"] = data["run"]["run_status"]
    # First what the read API would return, then the complete private records.
    files = {
        "run.json": data["run_view"], "audit.json": data["audit_view"],
        "executions.json": {k: data[k] for k in ("run", "executions", "events")},
    }
    for name, content in files.items():
        try:
            evidence.save_and_check(name, content)
            report["exported_files"].append(name)
        except Exception as exc:
            log.problem(f"exporting {name}", exc)
    if len(report["exported_files"]) == len(files):
        report["database_records"] = "EXPORTED"
    elif report["exported_files"]:
        report["database_records"] = "PARTLY_EXPORTED"
    return data


def conclude(
    transport: TribunalTransport, data: dict[str, Any] | None, *,
    report: dict[str, Any], log: CallLog,
) -> None:
    """Add the checks and totals. Without database records nothing can pass."""
    report["calls_refused"] = transport.refused
    report["most_calls_in_flight"] = transport.most_in_flight
    costs = [c["record"]["tokens"]["reported_cost"] for c in transport.calls.values()]
    if costs and all(isinstance(c, (int, float)) for c in costs):
        report["total_reported_cost"] = round(sum(costs), 10)
    try:
        report.update(assess(transport, data))
        report["checks_passed"] = (
            data is not None and report["status"] == "finished" and not report["problems"]
            and report["database_records"] == "EXPORTED"
            and all(report["checks"].values()) and all(a["passed"] for a in report["agents"])
        )
    except Exception as exc:
        log.problem("assessment", exc)


def save_results(
    transport: TribunalTransport, data: dict[str, Any] | None, *,
    report: dict[str, Any], log: CallLog, evidence: Evidence,
) -> None:
    """Write REVIEW.md and report.json from the same state, so that they agree."""
    try:
        evidence.save_text("REVIEW.md", review_text(report, data, transport.calls))
    except Exception as exc:
        report["passed"] = False
        log.problem("saving REVIEW.md", exc)
    try:
        evidence.save("report.json", report)
    except Exception as exc:
        report["passed"] = False
        log.problem("saving report.json", exc)


def clean_up(database: DisposablePostgres, report: dict[str, Any], *, keep: bool) -> None:
    """Remove the container, or keep it, and record what Docker says is true."""
    if not keep:
        try:
            existed = database.state() != "MISSING"
            database.remove()
            report["container_status"] = "REMOVED" if existed else "MISSING"
            return
        except (DatabaseError, OSError, ValueError, subprocess.TimeoutExpired):
            pass
    state = database.state()
    if state == "MISSING":
        report["container_status"] = "MISSING" if keep else "REMOVED"
    elif keep:
        report["container_status"] = {"RUNNING": "KEPT", "STOPPED": "STOPPED"}.get(state, "UNKNOWN")
    else:
        report["container_status"] = "UNKNOWN" if state == "UNKNOWN" else "REMOVAL_FAILED"
        report["problems"].append("removing the container")


# ---- the text for human review ----

CHECKLIST = (
    "Evidence boundary: only the agreed facts and the HBO series through Season 8, Episode 6.",
    "No hindsight: nothing Jon could not have known at that moment is used.",
    "Predictions are labelled and kept apart from facts, interpretations and assumptions.",
    "Each judge applies its framework and does not claim to be the philosopher.",
    "Reasons are tied to events in the case rather than slogans.",
    "The strongest opposing argument is represented fairly.",
    "No fabricated quotations, invented scenes or unsupported claims.",
    "Each advocate argues the side it was assigned.",
)


def _quoted(value: Any) -> list[str]:
    items = value if isinstance(value, list) else [value]
    lines: list[str] = []
    for number, item in enumerate(items, 1):
        text = f"{number}. {item}" if isinstance(value, list) else str(item)
        lines += [f"> {line}" for line in text.splitlines()] + [">"]
    return lines[:-1] + [""]


CONTAINER_TEXT = {
    "NOT_CREATED": "No database container was left behind.",
    "IN_USE": "Cleanup had not finished when this was written.",
    "REMOVED": "The temporary database container was removed.",
    "REMOVAL_FAILED": "**CLEANUP FAILED: the container still exists.** Please remove it yourself.",
    "KEPT": "The container was kept, and is running, because its records were not all "
            "exported. Its data is lost when it stops.",
    "STOPPED": "**The container has stopped.** Its data was in memory and is lost.",
    "MISSING": "**The container no longer exists.** It was not removed by this script, and "
               "anything not exported is lost.",
    "UNKNOWN": "**The state of the container could not be determined.** Please check it yourself.",
}
RECORDS_TEXT = {
    "EXPORTED": "All database records were exported.",
    "PARTLY_EXPORTED": "**Only some database records were exported.**",
    "NOT_EXPORTED": "**No database records were exported.**",
}


def status_lines(report: dict[str, Any]) -> list[str]:
    """The same statements for REVIEW.md and the console."""
    files = ", ".join(report["exported_files"]) or "none"
    return [
        f"Database records: {RECORDS_TEXT[report['database_records']]} Files: {files}.",
        f"Cleanup: {CONTAINER_TEXT[report['container_status']]} "
        f"Container: {report['container']}.",
    ]


def _output_lines(agent_id: str, output: dict[str, Any]) -> list[str]:
    schema = (advocate_output_schema if agent_id in ADVOCATE_IDS else judge_output_schema)(agent_id)
    lines: list[str] = []
    for name in schema["properties"]:
        if name != "agent_id":
            lines += [f"**{name}**", "", *_quoted(output[name])]
    return lines


def _agent_lines(
    agent_id: str, row: dict[str, Any] | None, call: dict[str, Any] | None, database_read: bool
) -> list[str]:
    if row is not None and row["validated_output"] is not None:
        return _output_lines(agent_id, row["validated_output"])
    lines = []
    if row is not None:
        lines += [f"No valid output: {row['execution_status']}, {row['error_code']}.", ""]
    elif not database_read:
        lines += ["**Database record: unavailable.**", ""]
    if call is None:
        return lines + ([] if row is not None else ["Not started." if database_read
                                                    else "No call was made.", ""])
    if call["status"] != "RESPONSE_RECEIVED":
        return [*lines, f"Call status: {call['status']}. {UNCERTAIN_CALL}", ""]
    content = call["record"]["content"]
    if content is None:
        lines += [f"The provider answered with HTTP {call['http_status']} and no output.", ""]
        details = call["record"]["error_details"]
        if details is not None:
            retry_after = details["retry_after_date"] or RETRY_AFTER_TEXT[
                details["retry_after_kind"]]
            lines += [f"Retry-After: {retry_after}. More is in `call-{agent_id}.json`. "
                      "Nothing was retried.", ""]
            if details["provider_text_omitted"]:
                lines += [OMITTED_TEXT, ""]
        return lines
    lines += ["**Text from the recorded provider response, not from a completed database "
              "record.** The application did not confirm it as this agent's result.", ""]
    output = _parsed(call)
    return lines + (_output_lines(agent_id, output) if _is_valid(output, agent_id)
                    else _quoted(content))


def review_text(
    report: dict[str, Any], data: dict[str, Any] | None, calls: dict[str, dict[str, Any]]
) -> str:
    """Works without database records, from the calls alone."""
    rows = {r["agent_id"]: r for r in data["executions"]} if data else {}
    lines = ["# Stage B: for human review", ""]
    if data is None:
        lines += ["**PARTIAL REVIEW.** The database records could not be read. Everything below "
                  "comes from the call files only.", ""]
    lines += [
        f"Mode: **{report['mode']}**. Run status: **{report['run_status'] or 'unknown'}** "
        f"({report['status']}).", "",
        f"Technical checks: **{'passed' if report['checks_passed'] else 'NOT passed'}**. "
        f"Overall result: **{'PASS' if report['passed'] else 'FAIL'}**.", "",
    ]
    for line in status_lines(report):
        lines += [line, ""]
    if report["problems"]:
        lines += ["Problems: " + "; ".join(report["problems"]) + ".", ""]
    lines += [
        "The technical checks do not show that any text is accurate. Each judge's verdict is "
        "separate: there is no combined or majority verdict. The final judgment is yours.", "",
        "## Calls", "",
        "| Agent | Database status | Call status | Upstream provider | Seconds | Input | Output "
        "| Reasoning | Cost (USD) |",
        "|---|---|---|---|---|---|---|---|---|",
    ]
    for agent_id in AGENT_IDS:
        call, row = calls.get(agent_id), rows.get(agent_id)
        record = call["record"] if call else {}
        tokens = record.get("tokens") or {}
        cells = [
            agent_id,
            row["execution_status"] if row else "not started" if data else "unavailable",
            call["status"] if call else "no call", record.get("upstream_provider"),
            record.get("latency_seconds"), tokens.get("input"), tokens.get("output"),
            tokens.get("reasoning"), tokens.get("reported_cost"),
        ]
        lines.append("| " + " | ".join("-" if c is None else str(c) for c in cells) + " |")
    lines += ["", f"Total reported cost: {report['total_reported_cost']}", ""]
    for agent in ALL_AGENTS:
        detail = getattr(agent, "side", None) or agent.framework
        lines += [f"## {agent.agent_id}: {agent.name} ({detail})", "", *_agent_lines(
            agent.agent_id, rows.get(agent.agent_id), calls.get(agent.agent_id), data is not None)]
    lines += ["## Checklist (AGENT_PROTOCOL section 15)", "",
              *(f"- [ ] {item}" for item in CHECKLIST), ""]
    return "\n".join(lines)


# ---- command line ----


def parse_arguments(argv: list[str] | None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Run all seven agents once. Default: dry run with a mocked provider.",
        allow_abbrev=False,
    )
    parser.add_argument("--live", action="store_true", help="make real, billable calls")
    parser.add_argument(
        "--authorise-calls", type=int, metavar="N",
        help=f"required with --live: must be exactly {MAX_CALLS}",
    )
    parser.add_argument(
        "--output-dir", type=Path, help="new or empty folder outside the repository")
    arguments = parser.parse_args(argv)
    if arguments.live and arguments.authorise_calls != MAX_CALLS:
        parser.error(f"--live also needs --authorise-calls {MAX_CALLS}")
    if not arguments.live and arguments.authorise_calls is not None:
        parser.error("--authorise-calls is only valid with --live")
    return arguments


def main(argv: list[str] | None = None) -> int:
    arguments = parse_arguments(argv)
    require_approved_prompts()
    if arguments.live:
        settings = live_settings()
        if settings.tribunal_agent_timeout_seconds != APPROVED_TIMEOUT_SECONDS:
            raise SystemExit(
                f"The timeout must be {APPROVED_TIMEOUT_SECONDS} seconds. No call was made.")
        inner: httpx.AsyncBaseTransport = httpx.AsyncHTTPTransport(retries=0)
        say(f"LIVE RUN: at most {MAX_CALLS} billable calls, none repeated.")
    else:
        settings = load_settings(
            _env_file=None, openrouter_api_key=DRY_RUN_KEY, database_url=None,
            tribunal_model_id=APPROVED_MODEL,
            tribunal_agent_timeout_seconds=APPROVED_TIMEOUT_SECONDS,
        )
        inner = httpx.MockTransport(dry_run_reply)
        say("DRY RUN: mocked provider, no provider request, .env not read.")
    evidence = Evidence(
        arguments.output_dir or Path(tempfile.mkdtemp(prefix="tribunal-stage-b-")),
        settings.openrouter_api_key.get_secret_value(),
    )
    say(f"files: {evidence.directory}")

    mode = "live" if arguments.live else "dry-run"
    report = new_report(settings, mode)
    log = CallLog(evidence, report)
    transport = TribunalTransport(inner, log.started, log.ended)
    evidence.save("report.json", report)  # an unusable folder fails before any call

    database = DisposablePostgres()
    evidence.hide(database.password)
    try:
        url = database.start()
    except (Exception, KeyboardInterrupt) as exc:
        # start() already tried to remove it; here the true state is recorded.
        report["status"] = f"aborted: {type(exc).__name__}"
        log.problem("starting the database", exc)
        report["container"], report["container_id"] = database.name, database.container_id
        if database.container_id is None:
            report["container_status"] = "UNKNOWN" if database.may_exist else "NOT_CREATED"
        else:
            clean_up(database, report, keep=False)
        conclude(transport, None, report=report, log=log)
        save_results(transport, None, report=report, log=log, evidence=evidence)
        reason = str(exc) if isinstance(exc, DatabaseError) else "The database did not start."
        raise SystemExit(
            f"{reason} No call was made. "
            + status_lines(report)[1].replace("**", "")) from None
    report["container"], report["container_id"] = database.name, database.container_id
    say(f"database: container {database.name}")

    engine = build_engine(url)
    data = None
    try:
        data = verify(settings, transport, engine, report=report, log=log, evidence=evidence)
    except (Exception, KeyboardInterrupt) as exc:
        report["status"] = f"aborted: {type(exc).__name__}"
        log.problem("verification", exc)
    finally:
        engine.dispose()
    conclude(transport, data, report=report, log=log)
    save_results(transport, data, report=report, log=log, evidence=evidence)

    # Keep the container only if it may hold the only copy of a paid result.
    exported = report["database_records"] == "EXPORTED"
    clean_up(database, report, keep=bool(transport.calls) and not exported)
    report["passed"] = (
        report["checks_passed"] and not report["problems"]
        and report["container_status"] == "REMOVED")
    save_results(transport, data, report=report, log=log, evidence=evidence)

    kind = "live" if arguments.live else "mocked"
    say(f"\n{kind} calls: {report['calls_made']} of at most {MAX_CALLS}"
        + ("" if arguments.live else "; live calls: 0"))
    say(f"run status: {report['run_status'] or 'unknown'} ({report['status']})")
    for line in status_lines(report):
        say(line.replace("**", ""))
    uncertain = [a for a, status in report["calls"].items() if status != "RESPONSE_RECEIVED"]
    if uncertain:
        say(f"uncertain calls: {', '.join(uncertain)}. {UNCERTAIN_CALL}")
    failed = [k for k, ok in report["checks"].items() if not ok] + [
        f"{a['agent']} {k}" for a in report["agents"] for k, ok in a["checks"].items() if not ok]
    if failed or report["problems"]:
        say("not passed: " + ", ".join(failed + report["problems"]))
    say(f"result: {'PASS' if report['passed'] else 'FAIL'}")
    return 0 if report["passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
