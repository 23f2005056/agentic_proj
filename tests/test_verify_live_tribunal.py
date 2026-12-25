"""The Stage B script, always with a mocked provider. No provider is contacted.

Runs use a disposable local PostgreSQL database, like the script itself.
"""

import asyncio
import io
import json
import os
import re
import signal
import socket
import subprocess
import sys
from datetime import datetime
from pathlib import Path
from types import SimpleNamespace

import httpx
import pytest
from sqlalchemy import select

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend" / "scripts"))

import verify_live_tribunal as script  # noqa: E402

from app.agents.registry import ADVOCATE_IDS, JUDGE_IDS  # noqa: E402
from app.db.models import AgentExecution  # noqa: E402
from app.db.session import build_engine, create_session_factory  # noqa: E402
from app.providers.errors import UnsupportedStructuredOutputError  # noqa: E402
from app.providers.openrouter import OPENROUTER_URL  # noqa: E402

KEY = "sk-or-v1-STAGEBSECRET"
LIVE = ["--live", "--authorise-calls", "7"]
ALL = ADVOCATE_IDS + JUDGE_IDS


@pytest.fixture(autouse=True)
def no_outside_connection(monkeypatch):
    """asyncio resolves a name before it connects, so this stops every provider call."""
    real = socket.getaddrinfo

    def refuse(host, *args, **kw):
        if host not in ("127.0.0.1", "localhost", None):
            raise AssertionError("network access attempted")
        return real(host, *args, **kw)

    monkeypatch.setattr(socket, "getaddrinfo", refuse)


class Provider:
    """The dry-run mock, except that ``changes[agent_id]`` replaces that agent's reply."""

    def __init__(self, changes=None):
        self.changes, self.requests = changes or {}, []

    async def __call__(self, request):
        body = json.loads(request.content)
        agent_id = agent_of(body)
        self.requests.append((agent_id, body))
        change = self.changes.get(agent_id)
        if isinstance(change, Exception):
            raise change
        reply = await script.dry_run_reply(request)
        return change(reply) if change else reply

    @property
    def agents(self):
        return [a for a, _ in self.requests]


def agent_of(body):
    return body["response_format"]["json_schema"]["schema"]["properties"]["agent_id"]["enum"][0]


def altered(content=None, output=None, choice=None, **changes):
    """Change a valid reply: its text, some output fields, its choice or its envelope."""
    def change(reply):
        body = json.loads(reply.content)
        message = body["choices"][0]["message"]
        if output:
            message["content"] = json.dumps({**json.loads(message["content"]), **output})
        if content is not None:
            message["content"] = content
        body["choices"][0].update(choice or {})
        return httpx.Response(200, json={**body, **changes})
    return change


class Database:
    """Stands in for the container: a migrated database made by the test fixtures."""

    def __init__(self, url):
        self.url, self.name, self.password, self.removed = url, "fake", "DB-PASSWORD", False
        self.container_id, self.reported_state = "f" * 64, "RUNNING"

    def start(self):
        return self.url

    def remove(self):
        self.removed = True

    def state(self):
        return "MISSING" if self.removed else self.reported_state


@pytest.fixture
def live(monkeypatch, tmp_path, pg_url):
    """Run the live path with only the network and the container replaced."""
    folder = tmp_path / "evidence"
    database = Database(pg_url)
    monkeypatch.setattr(script, "DisposablePostgres", lambda: database)
    monkeypatch.setenv("OPENROUTER_API_KEY", KEY)

    def run(provider):
        if provider is not None:  # None: keep the real network layer
            monkeypatch.setattr(
                script.httpx, "AsyncHTTPTransport", lambda **kw: httpx.MockTransport(provider))
        code = script.main([*LIVE, "--output-dir", str(folder)])
        return SimpleNamespace(
            code=code, report=read(folder, "report.json"), folder=folder, database=database)

    return run


def read(folder, name):
    return json.loads((folder / name).read_text(encoding="utf-8"))


def statuses(result):
    return {a["agent"]: a["execution_status"] for a in result.report["agents"]}


# ---- the complete run ----


def test_seven_agents_run_once_and_the_judges_use_the_real_outputs(live, capsys):
    usage = {"prompt_tokens": 9, "completion_tokens": 5, "total_tokens": 14, "cost": 0.01,
             "completion_tokens_details": {"reasoning_tokens": 2}}
    marks = {a: f"MARK {a} <é>" for a in ADVOCATE_IDS}

    provider = Provider(
        {a: altered(output={"position": marks[a]}, usage=usage) for a in ADVOCATE_IDS}
        | {j: altered(usage=usage, provider="Upstream") for j in JUDGE_IDS})
    result = live(provider)
    report = result.report
    assert result.code == 0 and report["passed"] and report["run_status"] == "COMPLETED"
    assert (report["mode"], report["status"], report["calls_made"]) == ("live", "finished", 7)
    assert provider.agents == list(ALL)
    assert (report["max_concurrent"], report["most_calls_in_flight"]) == (1, 1)
    assert report["total_reported_cost"] == 0.07
    assert all(all(a["checks"].values()) and len(a["checks"]) == 16 for a in report["agents"])
    assert len(report["checks"]) == 11 and all(report["checks"].values())

    judges = [body["messages"] for a, body in provider.requests if a in JUDGE_IDS]
    assert len({m[1]["content"] for m in judges}) == 1
    assert len({m[0]["content"] for m in judges}) == 3
    block = judges[0][1]["content"].split("<advocate_arguments>\n")[1].split(
        "\n</advocate_arguments>")[0]
    assert [e["argument"]["position"] for e in json.loads(block)] == list(marks.values())

    stored = read(result.folder, "executions.json")
    assert len(stored["executions"]) == 7 and len(stored["events"]) == 25
    assert all(e["raw_output"] and e["input_snapshot"]["system_message"]
               for e in stored["executions"])
    assert sorted(p.name for p in result.folder.iterdir()) == sorted(
        [f"call-{a}.json" for a in ALL]
        + ["report.json", "run.json", "audit.json", "executions.json", "REVIEW.md"])
    call = read(result.folder, "call-JUD-01.json")
    assert (call["upstream_provider"], call["tokens"]["reasoning"]) == ("Upstream", 2)

    review = (result.folder / "REVIEW.md").read_text(encoding="utf-8")
    assert all(mark in review for mark in marks.values())
    assert review.count("**verdict**") == 3 and review.count("**closing**") == 4
    assert result.database.removed and report["container_status"] == "REMOVED"
    assert report["database_records"] == "EXPORTED"
    assert report["calls"] == dict.fromkeys(ALL, "RESPONSE_RECEIVED")
    assert "Overall result: **PASS**" in review and "UNKNOWN" not in review
    written = "".join(p.read_text(encoding="utf-8") for p in result.folder.iterdir())
    for text in (written, capsys.readouterr().out):
        assert KEY not in text and "DB-PASSWORD" not in text
        assert "bearer" not in text.lower() and "authorization" not in text.lower()


def test_split_verdicts_are_kept_apart(live):
    result = live(Provider({"JUD-02": altered(output={"verdict": "JUSTIFIED"})}))
    assert result.code == 0  # no verdict is expected or preferred
    agents = read(result.folder, "run.json")["agents"]
    assert [a["attempts"][0]["validated_output"]["verdict"] for a in agents[4:]] == [
        "NOT JUSTIFIED", "JUSTIFIED", "NOT JUSTIFIED"]
    assert result.report["checks"]["no_combined_verdict"]
    assert "verdict" not in json.dumps({**result.report, "checks": {}})


# ---- failures ----

HTTP_ERROR = (lambda reply: httpx.Response(503), "FAILED", "PROVIDER_ERROR")
FAILURES = {
    "provider error": HTTP_ERROR,
    "rate limit": (lambda reply: httpx.Response(429, headers={"retry-after": "0"}),
                   "FAILED", "PROVIDER_ERROR"),
    "redirect": (lambda reply: httpx.Response(307, headers={"location": "https://example.com"}),
                 "FAILED", "PROVIDER_ERROR"),
    "timeout": (httpx.ReadTimeout("x"), "TIMED_OUT", "TIMEOUT"),
    "prose": (altered(content="My view."), "INVALID_OUTPUT", "OUTPUT_PARSE_ERROR"),
    "wrong agent": (altered(output={"agent_id": "ADV-09"}),
                    "INVALID_OUTPUT", "SCHEMA_VALIDATION_FAILED"),
    "truncated": (altered(choice={"finish_reason": "length"}),
                  "INVALID_OUTPUT", "OUTPUT_PARSE_ERROR"),
}


@pytest.mark.parametrize("case", FAILURES)
def test_an_advocate_failure_keeps_the_others_and_starts_no_judge(live, case):
    reply, status, code = FAILURES[case]
    provider = Provider({"ADV-02": reply})
    result = live(provider)
    assert result.code == 1 and not result.report["passed"]
    assert sorted(provider.agents) == list(ADVOCATE_IDS)  # no judge, no repeated call
    assert result.report["run_status"] == "INCOMPLETE"
    assert statuses(result) == {
        **dict.fromkeys(ADVOCATE_IDS, "COMPLETED"), "ADV-02": status,
        **dict.fromkeys(JUDGE_IDS)}
    assert result.report["agents"][1]["error_code"] == code
    stored = {e["agent_id"]: e for e in read(result.folder, "executions.json")["executions"]}
    assert stored["ADV-02"]["validated_output"] is None
    assert all(stored[a]["validated_output"] for a in ADVOCATE_IDS if a != "ADV-02")
    review = (result.folder / "REVIEW.md").read_text(encoding="utf-8")
    assert f"No valid output: {status}, {code}." in review and review.count("Not started.") == 3
    assert result.database.removed


@pytest.mark.parametrize("case", FAILURES)
def test_a_judge_failure_keeps_the_other_verdicts(live, case):
    reply, status, _ = FAILURES[case]
    provider = Provider({"JUD-01": reply})
    result = live(provider)
    assert result.code == 1 and result.report["run_status"] == "INCOMPLETE"
    assert sorted(provider.agents) == list(ALL) and result.report["calls_made"] == 7
    assert statuses(result) == {**dict.fromkeys(ALL, "COMPLETED"), "JUD-01": status}


def test_a_judge_setup_failure_keeps_four_advocates(live, monkeypatch):
    from app.orchestration import tribunal_judges

    monkeypatch.setattr(tribunal_judges, "JUDGE_PROFILES", {})
    provider = Provider()
    result = live(provider)
    assert result.code == 1 and sorted(provider.agents) == list(ADVOCATE_IDS)
    assert result.report["run_status"] == "INCOMPLETE"
    assert statuses(result) == {
        **dict.fromkeys(ADVOCATE_IDS, "COMPLETED"), **dict.fromkeys(JUDGE_IDS)}
    last = read(result.folder, "audit.json")["events"][-1]["event_data"]
    assert last["reason"] == "SETUP_FAILED"


def test_a_technically_wrong_reply_is_not_passed(live):
    """The application accepts these; the verification must not."""
    result = live(Provider({
        "ADV-01": altered(model="other/model"), "JUD-03": altered(provider=None)}))
    assert result.code == 1 and result.report["run_status"] == "COMPLETED"
    failed = {(a["agent"], k) for a in result.report["agents"]
              for k, ok in a["checks"].items() if not ok}
    assert failed == {("ADV-01", "served_model_matches"),
                      ("JUD-03", "upstream_provider_recorded")}


@pytest.mark.parametrize("stage", [ADVOCATE_IDS, JUDGE_IDS])
def test_ctrl_c_exports_what_exists_and_sends_nothing_more(live, pg_url, stage):
    """The interrupt arrives during the second call of a stage, the first being recorded."""
    first = stage[0]

    def first_is_recorded():
        engine = build_engine(pg_url)
        try:
            with create_session_factory(engine)() as session:
                return session.scalar(select(AgentExecution.execution_status).where(
                    AgentExecution.agent_id == first)) == "COMPLETED"
        finally:
            engine.dispose()

    class Interrupted(Provider):
        async def __call__(self, request):
            reply = await super().__call__(request)
            agent_id = agent_of(json.loads(request.content))
            if agent_id in stage and agent_id != first:
                if agent_id == stage[1]:
                    async with asyncio.timeout(20):
                        while not await asyncio.to_thread(first_is_recorded):
                            await asyncio.sleep(0.05)
                    signal.raise_signal(signal.SIGINT)
                await asyncio.sleep(30)
            return reply

    provider = Interrupted()
    result = live(provider)
    assert result.code == 1 and result.report["status"] == "aborted: KeyboardInterrupt"
    assert result.report["run_status"] == "INTERRUPTED"
    assert provider.agents == list(ALL[:ALL.index(stage[1]) + 1])
    after = statuses(result)
    assert after[first] == "COMPLETED"
    assert {after[a] for a in stage[1:]} == {"FAILED"}
    assert {a["error_code"] for a in result.report["agents"] if a["agent"] in stage[1:]} == {
        "PROCESS_INTERRUPTED"}
    assert read(result.folder, f"call-{first}.json")["content"]
    waiting = read(result.folder, f"call-{stage[1]}.json")
    assert (waiting["call_status"], waiting["provider_outcome"], waiting["failure"]) == (
        "NO_RESPONSE", "UNKNOWN", "CancelledError")
    assert "might be billable" in waiting["note"]
    assert result.database.removed


# ---- one agent at a time ----


@pytest.fixture
def short_timeout(monkeypatch):
    """A real one-second deadline in the real adapter, in place of 120 seconds."""
    monkeypatch.setattr(script, "APPROVED_TIMEOUT_SECONDS", 1)
    monkeypatch.setenv("TRIBUNAL_AGENT_TIMEOUT_SECONDS", "1")


class Slow(Provider):
    """Every reply takes ``delay`` seconds, or the time given for that agent."""

    def __init__(self, delay, **special):
        super().__init__()
        self.delay, self.special, self.active, self.peak = delay, special, 0, 0

    async def __call__(self, request):
        self.active += 1
        self.peak = max(self.peak, self.active)
        try:
            agent_id = agent_of(json.loads(request.content)).replace("-", "")
            await asyncio.sleep(self.special.get(agent_id, self.delay))
            return await super().__call__(request)
        finally:
            self.active -= 1


def test_waiting_for_a_turn_does_not_use_up_the_timeout(live, short_timeout):
    """The fourth advocate waits longer than the deadline and still completes."""
    provider = Slow(0.45)
    result = live(provider)
    assert result.code == 0 and provider.peak == 1 and result.report["timeout_seconds"] == 1
    assert statuses(result) == dict.fromkeys(ALL, "COMPLETED")
    rows = {e["agent_id"]: e for e in read(result.folder, "executions.json")["executions"]}
    fourth = datetime.fromisoformat(rows["ADV-04"]["started_at"])
    assert (fourth - datetime.fromisoformat(rows["ADV-04"]["created_at"])).total_seconds() > 1
    for earlier, later in zip(ALL, ALL[1:]):  # a waiting agent has not started
        assert rows[earlier]["completed_at"] <= rows[later]["started_at"]


def test_the_timeout_still_ends_a_slow_call_and_the_next_agent_gets_its_own(live, short_timeout):
    provider = Slow(0.45, ADV02=30)
    result = live(provider)
    assert result.code == 1 and result.report["run_status"] == "INCOMPLETE"
    assert statuses(result) == {**dict.fromkeys(ADVOCATE_IDS, "COMPLETED"),
                                "ADV-02": "TIMED_OUT", **dict.fromkeys(JUDGE_IDS)}
    call = read(result.folder, "call-ADV-02.json")
    assert call["call_status"] == "NO_RESPONSE" and 0.9 <= call["latency_seconds"] < 5
    assert call["error_details"] is None and provider.agents == ["ADV-01", "ADV-03", "ADV-04"]


def test_overlapping_calls_would_be_noticed(live, monkeypatch):
    monkeypatch.setattr(script, "MAX_CONCURRENT", 4)
    real = script.check_run

    def check(transport, data):
        monkeypatch.setattr(script, "MAX_CONCURRENT", 1)
        return real(transport, data)

    monkeypatch.setattr(script, "check_run", check)
    result = live(Slow(0.3))
    assert result.code == 1 and not result.report["checks"]["one_call_at_a_time"]


# ---- provider errors ----

COMPANY, ACCOUNT = "Jane Doe Holdings", "123456789012"  # nothing marks these as identifiers
PRIVATE = (COMPANY, ACCOUNT, "JaneDoe", "user_2abcDEF9876", "someone@example.com", "acme-corp")
DATE = "Fri, 25 Dec 2026 13:10:00 GMT"


def leaks(text):
    return [private for private in (*PRIVATE, KEY) if private in text]


def refusal(status=402, text=COMPANY, **headers):
    """An error answer with ``text`` in every place a provider could write it."""
    return lambda reply: httpx.Response(status, headers=headers, json={
        "id": text, "model": text, "provider": text, "user_id": text,
        "usage": {"prompt_tokens": text, "cost": text},
        "error": {
            "code": status, "message": text, "detail": text,
            "metadata": {
                **dict.fromkeys(script.KNOWN_METADATA_FIELDS, text), text: text,
                "headers": {"X-RateLimit-Reset": text, text: text}},
        },
        "choices": [{"finish_reason": text, "message": {"content": text}}],
    })


@pytest.mark.parametrize("text", PRIVATE)
def test_no_text_of_a_refusal_is_exported(live, capsys, text):
    """Every file is searched, including the audit trail and the database records."""
    headers = {"x-account": text, "set-cookie": f"id={text}", "retry-after": text}
    provider = Provider({"ADV-01": refusal(text=text, **headers)})
    result = live(provider)
    assert result.code == 1 and provider.agents == list(ADVOCATE_IDS)  # nothing sent twice
    assert statuses(result)["ADV-01"] == "FAILED" and result.report["problems"] == []
    call = read(result.folder, "call-ADV-01.json")
    assert call["error_details"] == {
        "http_status": 402, "error_code": 402,
        "retry_after_kind": "REJECTED", "retry_after_date": None,
        "metadata_fields": sorted([
            *script.KNOWN_METADATA_FIELDS, "(other field)", "headers.X-RateLimit-Reset",
            "headers.(other field)"]),
        "provider_text_omitted": True}
    written = "".join(p.read_text(encoding="utf-8") for p in result.folder.iterdir())
    assert not leaks(written + capsys.readouterr().out)
    review = (result.folder / "REVIEW.md").read_text(encoding="utf-8")
    assert "Retry-After: not a valid delay or date, so not kept." in review
    assert review.count("provider message was omitted from this export for privacy") == 1


def nested(where, text):
    """An error whose metadata holds ``text`` deeper inside the answer."""
    metadata = {**dict.fromkeys(script.KNOWN_METADATA_FIELDS, text), "headers": {str(text): text},
                "previous_errors": [{"message": text, "metadata": {"provider_name": text}}]}
    error = {"code": 402, "message": text, "metadata": metadata}
    return lambda reply: {
        "choice": httpx.Response(200, json={"provider": text, "choices": [{"error": error}]}),
        "choice of a refusal": httpx.Response(402, json={"choices": [{"error": error}]}),
        "every choice": httpx.Response(200, json={
            "error": error, "choices": [{"error": error}, {"error": error}]}),
        "previous error": httpx.Response(402, json={"error": {"code": 402, "metadata": {
            "previous_errors": [error, {"error": error}]}}}),
        "error in an error": httpx.Response(402, json={"error": {"error": error}}),
        "redirect": httpx.Response(302, json={"provider": text, "choices": [
            {"message": {"content": str(text)}, "finish_reason": "stop"}]}),
    }[where]


@pytest.mark.parametrize("text", [COMPANY, ACCOUNT, int(ACCOUNT)])
@pytest.mark.parametrize("where", [
    "choice", "choice of a refusal", "every choice", "previous error", "error in an error",
    "redirect"])
def test_no_text_of_a_nested_error_is_exported(live, capsys, where, text):
    result = live(Provider({"ADV-01": nested(where, text)}))
    assert statuses(result)["ADV-01"] == "FAILED" and result.report["problems"] == []
    names = {p.name for p in result.folder.iterdir()}
    assert {"call-ADV-01.json", "report.json", "run.json", "audit.json", "executions.json",
            "REVIEW.md"} <= names
    for name in names:
        assert not leaks((result.folder / name).read_text(encoding="utf-8")), name
    assert not leaks(capsys.readouterr().out)
    details = read(result.folder, "call-ADV-01.json")["error_details"]
    assert details["error_code"] == (
        None if where in ("error in an error", "redirect") else 402)
    if "choice" in where:
        assert {"provider_name", "headers.(other field)"} <= set(details["metadata_fields"])


def test_an_error_in_a_later_choice_does_not_spoil_a_result_or_leak(live, capsys):
    def reply(ordinary):
        body = json.loads(ordinary.content)
        body["choices"].append({"error": {"message": COMPANY, "metadata": {
            "provider_name": COMPANY, "raw": ACCOUNT}}})
        return httpx.Response(200, json=body)

    result = live(Provider({"ADV-01": reply}))
    assert result.code == 0
    written = "".join(p.read_text(encoding="utf-8") for p in result.folder.iterdir())
    assert not leaks(written + capsys.readouterr().out)


@pytest.mark.parametrize("code", [-5551234, 37, 5551234, "345", COMPANY])
def test_an_unusual_code_does_not_reach_the_applications_message(live, code):
    result = live(Provider({
        "ADV-01": lambda _: httpx.Response(200, json={"error": {"code": code}})}))
    assert result.report["agents"][0]["safe_error_message"] == "The provider returned HTTP 200."


@pytest.mark.parametrize(("value", "kind", "shown"), [
    ("86413", "DELAY_SECONDS", "a valid delay in seconds, whose number is not kept"),
    (DATE, "HTTP_DATE", DATE), (None, "NONE", "none received")])
def test_a_valid_retry_after_is_described_and_not_acted_on(live, capsys, value, kind, shown):
    headers = {} if value is None else {"retry-after": value}
    provider = Provider({"ADV-01": refusal(**headers)})
    result = live(provider)
    assert provider.agents == list(ADVOCATE_IDS)
    details = read(result.folder, "call-ADV-01.json")["error_details"]
    assert (details["retry_after_kind"], details["retry_after_date"]) == (
        kind, value if kind == "HTTP_DATE" else None)
    review = (result.folder / "REVIEW.md").read_text(encoding="utf-8")
    assert f"Retry-After: {shown}." in review
    if kind == "DELAY_SECONDS":  # the number itself is in no file
        for path in result.folder.iterdir():
            assert not re.search(rf"(?<![0-9a-f]){value}(?![0-9a-f])",
                                 path.read_text(encoding="utf-8")), path.name
        assert value not in capsys.readouterr().out


@pytest.mark.parametrize("value", ["0", "7", "120", "604800"])
def test_a_valid_delay_is_only_indicated(value):
    assert script.describe_retry_after(value) == ("DELAY_SECONDS", None)


@pytest.mark.parametrize("value", [DATE, "Mon, 01 Feb 2027 00:00:00 GMT"])
def test_a_valid_date_is_kept(value):
    assert script.describe_retry_after(value) == ("HTTP_DATE", value)


@pytest.mark.parametrize("value", [
    *PRIVATE, "", " ", "604801", "-5", "+5", "1.5", "7 ", "7s", "1e3", "\u0667", "7\n",
    f"{DATE} {COMPANY}", f"{COMPANY} {DATE}", f"{DATE}\n", DATE.lower(),
    "Mon, 25 Dec 2026 13:10:00 GMT",  # the wrong day of the week
    "Fri, 32 Dec 2026 13:10:00 GMT", "Fri, 25 Dec 2026 13:10:00 EST", "2026-12-25T13:10:00Z",
])
def test_any_other_retry_after_is_rejected(value):
    assert script.describe_retry_after(value) == ("REJECTED", None)


@pytest.mark.parametrize("reply", [
    httpx.Response(503, text=f"<p>{COMPANY} {ACCOUNT}</p>"),
    httpx.Response(200, text=f"<p>{COMPANY} {ACCOUNT}</p>"),
    httpx.Response(302, text=COMPANY),
    httpx.Response(429, json=[COMPANY]),
    httpx.Response(200, json=COMPANY),
    httpx.Response(200, json={"error": COMPANY, "provider": COMPANY}),
    httpx.Response(200, json={"error": {"code": ACCOUNT, "metadata": {COMPANY: ACCOUNT}}}),
    httpx.Response(200, json={"provider": COMPANY, "choices": [
        {"error": {"message": COMPANY}, "message": {"content": COMPANY}}]}),
])
def test_an_error_answer_of_any_form_is_recorded_without_its_text(live, reply):
    result = live(Provider({"ADV-01": lambda _: reply}))
    assert statuses(result)["ADV-01"] == "FAILED" and result.report["problems"] == []
    details = read(result.folder, "call-ADV-01.json")["error_details"]
    assert details["http_status"] == reply.status_code and details["error_code"] is None
    assert details["provider_text_omitted"]
    assert not leaks("".join(p.read_text(encoding="utf-8") for p in result.folder.iterdir()))


def test_the_failure_is_still_classified_by_the_application(live):
    """The guard rebuilds an error, but its message still reaches the adapter."""
    result = live(Provider({"ADV-01": lambda _: httpx.Response(404, json={
        "provider": COMPANY, "error": {"message": "No endpoints found", "metadata": {}}})}))
    expected = UnsupportedStructuredOutputError.default_message
    assert result.report["agents"][0]["safe_error_message"] == expected


def recorded(status, body, unparsed=None):
    """The record of one answer."""
    return script.CallLog(None, {})._record({
        "number": 1, "agent": "ADV-01", "sent": body_for("ADV-01"), "status": "RESPONSE_RECEIVED",
        "failure": None, "http_status": status, "retry_after": None, "body": body,
        "unparsed_text": unparsed, "latency_seconds": 1, "started_after_seconds": 0,
        "started_at": "now"})


@pytest.mark.parametrize("code", [100, 402, 429, 599])
def test_an_http_like_error_code_is_kept(code):
    assert recorded(402, {"error": {"code": code}})["error_details"]["error_code"] == code


@pytest.mark.parametrize("code", [
    True, False, 99, 600, -402, 123456789012, 402.0, "402", *PRIVATE, None, ["x"], {"a": "x"}])
def test_any_other_error_code_is_not_exported(code):
    details = recorded(402, {"error": {"code": code}})["error_details"]
    assert details["error_code"] is None and details["http_status"] == 402


@pytest.mark.parametrize("value", [COMPANY, ACCOUNT, 123456789012, [COMPANY], {COMPANY: ACCOUNT}])
@pytest.mark.parametrize("field", sorted(script.KNOWN_METADATA_FIELDS))
def test_no_metadata_value_is_exported(field, value):
    record = recorded(402, {"error": {"code": 402, "metadata": {field: value}}})
    assert field in record["error_details"]["metadata_fields"]
    assert not leaks(json.dumps(record))


@pytest.mark.parametrize(("body", "unparsed", "omitted"), [
    ({"error": {"code": 402}}, None, False),
    ({"error": {"code": 402, "message": None, "metadata": {"raw": None}}}, None, False),
    (None, "", False),
    ({"error": {"message": COMPANY}}, None, True),
    ({"error": {"message": 123456789012}}, None, True),
    ({"error": {"detail": COMPANY}}, None, True),
    ({"error": {"metadata": {"raw": COMPANY}}}, None, True),
    ({"error": {"metadata": {"raw": {"a": [COMPANY]}}}}, None, True),
    ({"choices": [{"error": {"message": COMPANY}}]}, None, True),
    ({"error": COMPANY}, None, True), ([COMPANY], None, True),
    (None, COMPANY, True),
])
def test_omitted_provider_text_is_reported_correctly(body, unparsed, omitted):
    record = recorded(402, body, unparsed)
    assert record["error_details"]["provider_text_omitted"] is omitted
    assert not leaks(json.dumps(record))


# ---- evidence ----


def test_each_response_is_on_disk_when_its_call_ends(live, tmp_path):
    seen = []

    class Watching(Provider):
        async def __call__(self, request):
            seen.append({p.name for p in (tmp_path / "evidence").glob("call-*.json")
                         if json.loads(p.read_text(encoding="utf-8"))["content"]})
            return await super().__call__(request)

    assert live(Watching()).code == 0
    assert seen == [{f"call-{a}.json" for a in ALL[:number]} for number in range(7)]


def test_a_failed_export_keeps_the_database(live, monkeypatch, capsys):
    real = script.Evidence.save

    def save(self, name, data):
        if name == "executions.json":
            raise OSError(KEY)
        real(self, name, data)

    monkeypatch.setattr(script.Evidence, "save", save)
    result = live(Provider())
    assert result.code == 1 and result.report["database_records"] == "PARTLY_EXPORTED"
    assert result.report["exported_files"] == ["run.json", "audit.json"]
    assert result.report["problems"] == ["exporting executions.json: OSError"]
    assert result.report["container_status"] == "KEPT"
    assert not result.database.removed
    assert len(list(result.folder.glob("call-*.json"))) == 7
    out = capsys.readouterr().out
    review = (result.folder / "REVIEW.md").read_text(encoding="utf-8")
    assert all("The container was kept, and is running" in text for text in (out, review))
    assert KEY not in out
    engine = build_engine(result.database.url)
    with create_session_factory(engine)() as session:
        assert len(session.scalars(select(AgentExecution)).all()) == 7
    engine.dispose()


def test_an_unwritten_call_file_does_not_lose_the_response(live, monkeypatch):
    real = script.Evidence.save

    def save(self, name, data):
        if name == "call-ADV-01.json" and data["call_status"] != "IN_FLIGHT":
            raise OSError("disk full")
        real(self, name, data)

    monkeypatch.setattr(script.Evidence, "save", save)
    result = live(Provider())
    assert result.code == 1 and result.report["problems"] == ["saving call-ADV-01.json: OSError"]
    stored = read(result.folder, "executions.json")["executions"]
    assert stored[0]["raw_output"] and result.report["run_status"] == "COMPLETED"


@pytest.mark.parametrize("console", ["cp1252", "broken", "closed"])
def test_a_console_failure_does_not_lose_a_response(live, monkeypatch, tmp_path, console):
    """An unprintable provider name, a stream that always fails, and a closed one."""
    class Broken(io.StringIO):
        def write(self, text):
            raise OSError("no console")

    stream = Broken() if console == "broken" else io.TextIOWrapper(
        io.BytesIO(), encoding="cp1252")
    if console == "closed":
        stream.close()
    monkeypatch.setattr(sys, "stdout", stream)
    name = "\u7ef4\u5c3c\u65af"
    result = live(Provider(dict.fromkeys(ALL, altered(provider=name))))
    assert result.code == 0 and result.report["passed"] and result.report["problems"] == []
    assert statuses(result) == dict.fromkeys(ALL, "COMPLETED")
    assert {a["error_code"] for a in result.report["agents"]} == {None}
    for agent_id in ALL:
        call = read(result.folder, f"call-{agent_id}.json")
        assert call["content"] and call["upstream_provider"] == name
    assert all(e["raw_output"] for e in read(result.folder, "executions.json")["executions"])
    if console == "cp1252":
        stream.flush()
        assert b"\\u7ef4" in stream.buffer.getvalue()


def test_a_response_is_saved_before_it_is_printed(live, monkeypatch, tmp_path):
    saved = []

    def say(text):
        if text[:6] in ALL:
            saved.append(read(tmp_path / "evidence", f"call-{text[:6]}.json")["call_status"])

    monkeypatch.setattr(script, "say", say)
    assert live(Provider()).code == 0
    assert saved == ["RESPONSE_RECEIVED"] * 7


def test_each_call_is_recorded_before_it_is_sent(live, tmp_path):
    seen = {}

    class Watching(Provider):
        async def __call__(self, request):
            agent_id = agent_of(json.loads(request.content))
            seen[agent_id] = (read(tmp_path / "evidence", f"call-{agent_id}.json"),
                              read(tmp_path / "evidence", "report.json")["calls"][agent_id])
            return await super().__call__(request)

    assert live(Watching()).code == 0 and set(seen) == set(ALL)
    for call, in_report in seen.values():
        assert (call["call_status"], call["provider_outcome"], in_report) == (
            "IN_FLIGHT", "UNKNOWN", "IN_FLIGHT")
        assert "might have reached the provider" in call["note"]
        assert "might be billable" in call["note"] and call["started_at"]


def test_a_call_that_cannot_be_recorded_first_is_not_sent(live, monkeypatch):
    real = script.Evidence.save

    def save(self, name, data):
        if name == "call-ADV-01.json":
            raise OSError("disk full")
        real(self, name, data)

    monkeypatch.setattr(script.Evidence, "save", save)
    provider = Provider()
    result = live(provider)
    assert result.code == 1 and sorted(provider.agents) == ["ADV-02", "ADV-03", "ADV-04"]
    assert "ADV-01" not in result.report["calls"] and result.report["calls_made"] == 3
    assert "not sent" in result.report["calls_refused"][0]


def test_a_forced_termination_leaves_the_calls_in_flight(tmp_path, pg_url):
    """The process ends at once, without any cleanup, during the second call."""
    child = """
import asyncio, os, sys
sys.path[:0] = [sys.argv[1], sys.argv[2]]
import httpx
import verify_live_tribunal as script
from test_verify_live_tribunal import Database, LIVE
script.Settings.model_config["env_file"] = None  # never read the developer's file
script.DisposablePostgres = lambda: Database(os.environ.pop("CHILD_DATABASE"))
sent = []
async def provider(request):
    sent.append(1)
    if len(sent) == 2:
        os._exit(9)
    return await script.dry_run_reply(request)
httpx.AsyncHTTPTransport = lambda **kw: httpx.MockTransport(provider)
script.main([*LIVE, "--output-dir", sys.argv[3]])
"""
    folder = tmp_path / "e"
    env = {**os.environ, "OPENROUTER_API_KEY": KEY, "CHILD_DATABASE": pg_url}
    done = subprocess.run(
        [sys.executable, "-c", child, str(ROOT / "backend" / "scripts"), str(ROOT / "tests"),
         str(folder)], env=env, capture_output=True, text=True, timeout=60)
    assert done.returncode == 9, done.stderr
    assert sorted(p.name for p in folder.glob("call-*")) == [
        "call-ADV-01.json", "call-ADV-02.json"]
    assert read(folder, "call-ADV-01.json")["content"]
    call = read(folder, "call-ADV-02.json")
    assert (call["call_status"], call["provider_outcome"]) == ("IN_FLIGHT", "UNKNOWN")
    assert "might be billable" in call["note"] and "never sent again" in call["note"]
    report = read(folder, "report.json")
    assert report["calls"] == {"ADV-01": "RESPONSE_RECEIVED", "ADV-02": "IN_FLIGHT"}
    assert (report["passed"], report["container_status"]) == (False, "IN_USE")
    with pytest.raises(SystemExit, match="must be empty"):  # it is not resumed either
        script.Evidence(folder, KEY)


def test_a_lost_database_leaves_a_partial_review(
    postgres_server, monkeypatch, tmp_path, capsys
):
    """This test's own container is killed during the second call."""
    created = []

    class Lost(script.DisposablePostgres):
        def _create(self):
            super()._create()
            created.append(self.container_id)

    class Killing(Provider):
        async def __call__(self, request):
            reply = await super().__call__(request)
            if len(self.requests) == 2:
                await asyncio.to_thread(subprocess.run, ["docker", "kill", created[0]],
                                        capture_output=True, timeout=30)
            return reply

    provider = Killing()
    monkeypatch.setattr(script, "DisposablePostgres", Lost)
    monkeypatch.setattr(
        script.httpx, "AsyncHTTPTransport", lambda **kw: httpx.MockTransport(provider))
    monkeypatch.setenv("OPENROUTER_API_KEY", KEY)
    folder = tmp_path / "e"
    assert script.main([*LIVE, "--output-dir", str(folder)]) == 1
    assert len(created) == 1 and provider.agents == ["ADV-01", "ADV-02"]
    report = read(folder, "report.json")
    assert (report["database_records"], report["exported_files"], report["container_status"]) == (
        "NOT_EXPORTED", [], "MISSING")
    assert {a["database_record"] for a in report["agents"]} == {"UNAVAILABLE"}
    assert not report["passed"] and not report["checks_passed"]
    assert all(read(folder, f"call-{a}.json")["content"] for a in provider.agents)
    review = (folder / "REVIEW.md").read_text(encoding="utf-8")
    assert "**PARTIAL REVIEW.**" in review and review.count("**closing**") == 2
    assert review.count("**Database record: unavailable.**") == 7
    assert review.count("No call was made.") == 5
    for shown in (review, capsys.readouterr().out):
        assert "The container no longer exists." in shown and "was kept" not in shown
        assert "No database records were exported." in shown and KEY not in shown


@pytest.mark.parametrize(("state", "status"), [
    ("STOPPED", "STOPPED"), ("MISSING", "MISSING"), ("UNKNOWN", "UNKNOWN")])
def test_a_container_is_called_kept_only_if_it_is_running(live, monkeypatch, capsys, state, status):
    def lost(*args):
        raise OSError("gone")

    monkeypatch.setattr(script, "read_records", lost)
    monkeypatch.setattr(Database, "state", lambda self: state)
    result = live(Provider())
    assert result.code == 1 and result.report["container_status"] == status
    assert not result.database.removed and "was kept" not in capsys.readouterr().out


def test_a_briefly_locked_file_is_written_all_the_same(tmp_path, monkeypatch):
    evidence, real, failures = script.Evidence(tmp_path / "e", KEY), os.replace, [1, 1]

    def replace(*args):
        if failures:
            failures.pop()
            raise PermissionError
        real(*args)

    monkeypatch.setattr(script.os, "replace", replace)
    evidence.save("a.json", {"x": "\ud800"})  # not encodable as UTF-8
    assert read(tmp_path / "e", "a.json") == {"x": "\ud800"}


def test_an_incomplete_file_is_noticed(tmp_path, monkeypatch):
    evidence = script.Evidence(tmp_path / "e", KEY)
    evidence.save_and_check("a.json", {"x": KEY})  # compared after redaction
    monkeypatch.setattr(script.Evidence, "save", lambda self, name, data: (
        self.directory / name).write_text("{}", encoding="utf-8"))
    with pytest.raises(OSError):
        evidence.save_and_check("b.json", {"x": 1})


# ---- the guard ----


def body_for(agent_id, **changes):
    return {
        "model": script.APPROVED_MODEL, "stream": False,
        "messages": [{"role": "system", "content": "s"}, {"role": "user", "content": "u"}],
        "response_format": {"type": "json_schema", "json_schema": {
            "strict": True, "schema": {"properties": {"agent_id": {"enum": [agent_id]}}}}},
        "provider": {"require_parameters": True, "allow_fallbacks": False}, **changes}


def guarded(scenario, status=200):
    """Run ``scenario(client, guard)``; returns the guard and the agents really sent."""
    sent = []

    async def reply(request):
        sent.append(agent_of(json.loads(request.content)))
        await asyncio.sleep(0.01)
        return httpx.Response(status, json={})

    async def run():
        guard = script.TribunalTransport(
            httpx.MockTransport(reply), lambda call: None, lambda call: None)
        async with httpx.AsyncClient(transport=guard) as client:
            await scenario(client, guard)
        return guard

    return asyncio.run(run()), sent


def test_the_approved_limits_are_literal_and_match_the_application():
    assert (script.MAX_CALLS, script.APPROVED_ENDPOINT, script.APPROVED_MODEL,
            script.APPROVED_TIMEOUT_SECONDS) == (
        7, "https://openrouter.ai/api/v1/chat/completions", "qwen/qwen4-35b-a3b", 120)
    assert OPENROUTER_URL == script.APPROVED_ENDPOINT and len(ALL) == script.MAX_CALLS


def test_concurrent_calls_cannot_exceed_seven_or_repeat_an_agent():
    async def scenario(client, guard):
        for agents in (ADVOCATE_IDS, JUDGE_IDS):
            results = await asyncio.gather(
                *(client.post(script.APPROVED_ENDPOINT, json=body_for(a))
                  for a in agents * 10), return_exceptions=True)
            assert sum(isinstance(r, httpx.Response) for r in results) == len(agents)
        with pytest.raises(script.CallNotAllowed, match="limit"):
            await client.post(script.APPROVED_ENDPOINT, json=body_for("ADV-01"))

    guard, sent = guarded(scenario)
    assert sorted(sent) == list(ALL) and len(guard.refused) == 36 + 27 + 1


@pytest.mark.parametrize("status", [429, 500])
def test_a_judge_is_refused_until_four_advocates_were_answered(status):
    async def scenario(client, guard):
        with pytest.raises(script.CallNotAllowed, match="four answered"):
            await client.post(script.APPROVED_ENDPOINT, json=body_for("JUD-01"))
        for agent_id in ADVOCATE_IDS:
            await client.post(script.APPROVED_ENDPOINT, json=body_for(agent_id))
        with pytest.raises(script.CallNotAllowed, match="four answered"):
            await client.post(script.APPROVED_ENDPOINT, json=body_for("JUD-01"))

    assert guarded(scenario, status)[1] == list(ADVOCATE_IDS)


@pytest.mark.parametrize(("method", "url"), [
    ("GET", script.APPROVED_ENDPOINT), ("POST", script.APPROVED_ENDPOINT + "/"),
    ("POST", script.APPROVED_ENDPOINT + "?a=1"),
    ("POST", "http://openrouter.ai/api/v1/chat/completions"),
    ("POST", "https://openrouter.ai:8443/api/v1/chat/completions"),
    ("POST", "https://x@openrouter.ai/api/v1/chat/completions"),
    ("POST", "https://openrouter.ai/api/v1/models"),
    ("POST", "https://example.com/api/v1/chat/completions"),
])
def test_any_other_address_is_refused(method, url):
    async def scenario(client, guard):
        with pytest.raises(script.CallNotAllowed):
            await client.request(method, url, json=body_for("ADV-01"))

    guard, sent = guarded(scenario)
    assert sent == [] and guard.calls == {}


@pytest.mark.parametrize("change", [
    {"model": "other/model"}, {"models": ["a", "b"]}, {"max_tokens": 5}, {"stream": True},
    {"provider": {"require_parameters": True}},
    {"provider": {"require_parameters": True, "allow_fallbacks": True}},
    {"provider": {"require_parameters": False, "allow_fallbacks": False}},
    {"response_format": {"type": "json_object"}}, {"messages": []},
])
def test_a_request_without_the_approved_settings_is_refused(change):
    async def scenario(client, guard):
        with pytest.raises(script.CallNotAllowed, match="approved form"):
            await client.post(script.APPROVED_ENDPOINT, json=body_for("ADV-01", **change))

    assert guarded(scenario)[1] == []


def test_the_real_transport_connects_only_to_openrouter(live, monkeypatch):
    """The unmocked network layer, cut off where a connection would be opened."""
    import anyio

    opened = []

    async def refuse(remote_host, remote_port, **kw):
        opened.append((remote_host, remote_port))
        raise OSError("blocked by the test")

    monkeypatch.setattr(anyio, "connect_tcp", refuse)
    for name in ("HTTPS_PROXY", "HTTP_PROXY", "ALL_PROXY"):  # must not bypass the guard
        monkeypatch.setenv(name, "http://proxy.invalid:9")
    result = live(None)
    assert result.code == 1
    assert opened == [("openrouter.ai", 443)] * 4  # one per advocate, none repeated
    assert result.report["run_status"] == "INCOMPLETE"


# ---- authorisation and configuration ----


@pytest.fixture
def no_side_effects(monkeypatch):
    """Fail if a database container or a real transport is created."""
    def refuse(*args, **kw):
        raise AssertionError("must not be reached")

    monkeypatch.setattr(script, "DisposablePostgres", refuse)
    return monkeypatch


@pytest.mark.parametrize("argv", [
    ["--live"], ["--live", "--authorise-calls", "3"], ["--live", "--authorise-calls", "8"],
    ["--live", "--authorise-calls", "-7"], ["--authorise-calls", "7"],
    ["--liv", "--authorise-calls", "7"], ["--live", "--authorise", "7"],
])
def test_incomplete_authorisation_is_refused(no_side_effects, argv):
    with pytest.raises(SystemExit) as caught:
        script.main(argv)
    assert caught.value.code == 2


@pytest.mark.parametrize(("env", "named"), [
    ({"OPENROUTER_API_KEY": ""}, "OPENROUTER_API_KEY"),
    ({"DATABASE_URL": "postgresql+psycopg://u:PRIVATE@h/x"}, "DATABASE_URL"),
    ({"TRIBUNAL_MODEL_ID": "other/model"}, "TRIBUNAL_MODEL_ID"),
    ({"TRIBUNAL_AGENT_TIMEOUT_SECONDS": "300"}, "timeout"),
])
def test_an_unapproved_configuration_is_refused(no_side_effects, env, named):
    for name, value in {"OPENROUTER_API_KEY": KEY, **env}.items():
        no_side_effects.setenv(name, value)
    with pytest.raises(SystemExit) as caught:
        script.main(LIVE)
    message = str(caught.value.code)
    assert named in message and "No call was made" in message
    assert "PRIVATE" not in message and KEY not in message


@pytest.mark.parametrize("name", ["render_system_message", "render_judge_system_message"])
def test_changed_prompts_are_refused(no_side_effects, name):
    real = getattr(script, name)
    no_side_effects.setattr(script, name, lambda agent_id: real(agent_id) + " ")
    with pytest.raises(SystemExit, match="not the approved version"):
        script.main([])


def test_the_digests_are_the_approved_ones():
    from test_advocate_prompts import APPROVED_DIGESTS
    from test_judge_prompts import APPROVED_JUDGE_DIGESTS

    assert (script.ADVOCATE_DIGEST, script.JUDGE_DIGEST) == (
        APPROVED_DIGESTS["1.0.0"], APPROVED_JUDGE_DIGESTS["1.0.0"])
    assert script.prompt_digests() == {
        "advocates": script.ADVOCATE_DIGEST, "judges": script.JUDGE_DIGEST}


def test_the_script_does_not_load_the_web_application():
    code = (f"import runpy; runpy.run_path({str(Path(script.__file__))!r}); import sys; "
            "print([m for m in ('app.main', 'app.api.routes', 'app.api.run_actions') "
            "if m in sys.modules])")
    done = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, timeout=60)
    assert done.stdout.strip() == "[]", done.stderr


# ---- the container ----

ID = "a" * 64


class Docker:
    """A fake docker command holding one container."""

    def __init__(self, **changes):
        self.commands, self.exists, self.changes, self.name = [], False, changes, None

    def __call__(self, *arguments, timeout=30, env=None):
        self.commands.append(arguments)
        if arguments[0] == "image":
            return self.result(self.changes.get("image", 0))
        if arguments[0] == "run":
            self.name, self.env, self.exists = arguments[arguments.index("--name") + 1], env, True
            if self.changes.get("run") == "timeout":
                raise subprocess.TimeoutExpired("docker", timeout)
            return self.result(0, ID + "\n")
        if arguments[0] == "inspect":
            if self.changes.get("daemon") == "down":
                return self.result(1, "", "failed to connect to the docker API")
            if not self.exists:
                return self.result(1, "", "Error: No such container")
            if "--format" in arguments:
                return self.result(0, ID + "\n")
            details = {
                "Id": ID, "Name": f"/{self.name}", "Mounts": [], "State": {"Running": True},
                "HostConfig": {"PortBindings": {"5432/tcp": [{"HostIp": "127.0.0.1"}]},
                               "Tmpfs": {script.DATA_DIRECTORY: ""}},
            }
            return self.result(0, json.dumps([{**details, **self.changes.get("details", {})}]))
        if arguments[0] == "rm":
            self.exists = self.changes.get("rm") == "ignored"
            return self.result(0)
        raise AssertionError(arguments)

    @staticmethod
    def result(code, stdout="", stderr=""):
        return SimpleNamespace(returncode=code, stdout=stdout, stderr=stderr)

    @property
    def removals(self):
        return [c for c in self.commands if c[0] in ("rm", "stop", "kill", "volume", "system")]


def test_the_container_is_isolated_and_the_password_is_not_on_the_command_line():
    docker = Docker()
    database = script.DisposablePostgres(docker)
    database._create()
    database._require_isolated()
    command = next(c for c in docker.commands if c[0] == "run")
    assert command[command.index("--publish") + 1] == "127.0.0.1::5432"
    assert command[command.index("--tmpfs") + 1] == script.DATA_DIRECTORY
    assert "--volume" not in command and "-v" not in command and "--rm" in command
    assert command[-1] == "postgres:17-alpine"
    assert not any(database.password in part for part in command)
    assert docker.env["POSTGRES_PASSWORD"] == database.password and len(database.password) == 48
    other = script.DisposablePostgres(docker)
    assert (other.name, other.password) != (database.name, database.password)


def test_only_the_created_container_is_removed_by_its_full_id():
    docker = Docker()
    database = script.DisposablePostgres(docker)
    database._create()
    database.remove()
    database.remove()  # nothing left to do
    assert docker.removals == [("rm", "--force", ID)]


@pytest.mark.parametrize("changes", [
    {"details": {"Name": "/aml-sentinel-neo4j"}}, {"details": {"Id": "b" * 64}},
    {"daemon": "down"},
])
def test_a_container_that_is_not_certainly_ours_is_never_removed(changes):
    docker = Docker(**changes)
    database = script.DisposablePostgres(docker)
    database._create()
    with pytest.raises(script.DatabaseError):
        database.remove()
    assert docker.removals == []


@pytest.mark.parametrize("changes", [
    {"run": "timeout"},
    {"details": {"Mounts": [{"Type": "volume"}]}},
    {"details": {"HostConfig": {"PortBindings": {"5432/tcp": [{"HostIp": "0.0.0.0"}]},
                                "Tmpfs": {script.DATA_DIRECTORY: ""}}}},
    {"details": {"HostConfig": {"PortBindings": {"5432/tcp": [{"HostIp": "127.0.0.1"}]}}}},
])
def test_a_container_that_cannot_be_used_is_removed_again(changes):
    docker = Docker(**changes)
    with pytest.raises(script.DatabaseError):
        script.DisposablePostgres(docker).start()
    assert docker.removals == [("rm", "--force", ID)]


def test_without_docker_nothing_is_called(monkeypatch, tmp_path):
    monkeypatch.setenv("OPENROUTER_API_KEY", KEY)
    database = script.DisposablePostgres(Docker(image=1))
    monkeypatch.setattr(script, "DisposablePostgres", lambda: database)
    monkeypatch.setattr(script.httpx, "AsyncHTTPTransport", lambda **kw: httpx.MockTransport(
        lambda request: pytest.fail("called")))
    with pytest.raises(SystemExit, match="No call was made"):
        script.main([*LIVE, "--output-dir", str(tmp_path / "e")])


@pytest.mark.parametrize(("state", "status", "text"), [
    ("RUNNING", "REMOVAL_FAILED", "CLEANUP FAILED: the container still exists."),
    ("UNKNOWN", "UNKNOWN", "could not be determined"),
])
def test_a_container_that_cannot_be_removed_is_reported(
    live, monkeypatch, capsys, state, status, text
):
    def fail(self):
        self.reported_state = state
        raise script.DatabaseError("x")

    monkeypatch.setattr(Database, "remove", fail)
    result = live(Provider())
    report, review = result.report, (result.folder / "REVIEW.md").read_text(encoding="utf-8")
    out = capsys.readouterr().out
    assert result.code == 1 and report["checks_passed"] and not report["passed"]
    assert report["container_status"] == status and report["database_records"] == "EXPORTED"
    assert report["problems"] == ["removing the container"]
    assert "Overall result: **FAIL**" in review and "result: FAIL" in out
    for shown in (review, out):
        assert text in shown and "was removed" not in shown


def test_a_container_left_by_a_failed_start_is_reported(monkeypatch, tmp_path):
    docker = Docker(rm="ignored", details={"Mounts": [{"Type": "volume"}]})
    database = script.DisposablePostgres(docker)
    monkeypatch.setattr(script, "DisposablePostgres", lambda: database)
    with pytest.raises(SystemExit, match="No call was made.*CLEANUP FAILED"):
        script.main(["--output-dir", str(tmp_path / "e")])
    report = read(tmp_path / "e", "report.json")
    assert (report["container_status"], report["container_id"]) == ("REMOVAL_FAILED", ID)
    assert report["calls"] == {} and not report["passed"]
    assert "CLEANUP FAILED" in (tmp_path / "e" / "REVIEW.md").read_text(encoding="utf-8")
    assert {c[-1] for c in docker.removals} == {ID}


@pytest.mark.parametrize(("changes", "status"), [
    ({"image": 1}, "NOT_CREATED"), ({"run": "timeout"}, "NOT_CREATED"),
    ({"run": "timeout", "daemon": "down"}, "UNKNOWN"),
])
def test_a_failed_start_claims_only_what_docker_confirmed(monkeypatch, tmp_path, changes, status):
    database = script.DisposablePostgres(Docker(**changes))
    monkeypatch.setattr(script, "DisposablePostgres", lambda: database)
    with pytest.raises(SystemExit, match="No call was made"):
        script.main(["--output-dir", str(tmp_path / "e")])
    assert read(tmp_path / "e", "report.json")["container_status"] == status


@pytest.mark.parametrize(("changes", "expected"), [
    ({}, "RUNNING"), ({"details": {"State": {"Running": False}}}, "STOPPED"),
    ({"details": {"Id": "b" * 64}}, "UNKNOWN"), ({"daemon": "down"}, "UNKNOWN"),
])
def test_the_container_state_is_asked_for_by_its_exact_id(changes, expected):
    docker = Docker(**changes)
    database = script.DisposablePostgres(docker)
    database._create()
    assert database.state() == expected
    assert docker.commands[-1] == ("inspect", "--type", "container", ID)
    docker.changes, docker.exists = {}, False
    assert database.state() == "MISSING"


def test_the_dry_run_uses_a_real_container_and_removes_it(
    postgres_server, monkeypatch, tmp_path, capsys
):
    """``postgres_server`` only makes sure that Docker is available."""
    def containers():
        listed = subprocess.run(["docker", "ps", "--all", "--quiet", "--no-trunc"],
                                capture_output=True, text=True, timeout=30)
        return set(listed.stdout.split())

    def refuse(**kw):
        raise AssertionError("a real transport was created")

    monkeypatch.setattr(script.httpx, "AsyncHTTPTransport", refuse)
    monkeypatch.setenv("OPENROUTER_API_KEY", KEY)
    monkeypatch.setenv("DATABASE_URL", "postgresql+psycopg://u:p@db.invalid/x")
    created = []
    real = script.DisposablePostgres._create
    monkeypatch.setattr(script.DisposablePostgres, "_create", lambda self: (
        real(self), created.append(self.container_id)))

    before = containers()
    assert script.main(["--output-dir", str(tmp_path / "e")]) == 0
    assert len(created) == 1 and created[0] not in before
    assert created[0] not in containers()
    report = read(tmp_path / "e", "report.json")
    assert (report["mode"], report["calls_made"], report["container_status"]) == (
        "dry-run", 7, "REMOVED")
    assert report["container_id"] == created[0]
    assert {a["call"]["upstream_provider"] for a in report["agents"]} == {"dry-run-mock"}
    out = capsys.readouterr().out
    assert "live calls: 0" in out and KEY not in out + json.dumps(report)
