"""The live verification script, always with a mocked provider. No network."""

import asyncio
import importlib.util
import json
import socket
import subprocess
import sys
from pathlib import Path

import httpx
import pytest

from app.agents.registry import ADVOCATE_IDS, JUDGE_IDS
from app.agents.schemas import validate_advocate_output
from app.config import Settings
from app.providers.openrouter import OPENROUTER_URL

ROOT = Path(__file__).resolve().parents[1]
PATH = ROOT / "backend" / "scripts" / "verify_live_judges.py"
KEY = "sk-or-v1-SCRIPTSECRET"
LIVE = ["--live", "--authorise-calls", "3"]


def load():
    spec = importlib.util.spec_from_file_location("verify_live_judges", PATH)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


script = load()


@pytest.fixture(autouse=True)
def isolated(monkeypatch):
    """No test here may open a connection or read a developer's .env file."""
    real = socket.socket.connect

    def refuse(self, address, *args):
        if not (isinstance(address, tuple) and address[0] in ("127.0.0.1", "::1")):
            raise AssertionError("network access attempted")
        return real(self, address, *args)

    monkeypatch.setattr(socket.socket, "connect", refuse)
    monkeypatch.setitem(Settings.model_config, "env_file", None)


class Provider:
    """The dry-run mock, except that ``changes[n]`` replaces the reply to call n."""

    def __init__(self, changes=None):
        self.changes, self.agents, self.active = changes or {}, [], 0

    async def __call__(self, request):
        body = json.loads(request.content)
        self.agents.append(
            body["response_format"]["json_schema"]["schema"]["properties"]["agent_id"]["enum"][0])
        assert self.active == 0  # one at a time
        self.active += 1
        await asyncio.sleep(0)
        self.active -= 1
        change = self.changes.get(len(self.agents))
        if isinstance(change, Exception):
            raise change
        return change(request) if change else script.dry_run_reply(request)


def altered(content=None, choice=None, **changes):
    def reply(request):
        body = json.loads(script.dry_run_reply(request).content)
        if content is not None:
            body["choices"][0]["message"]["content"] = content
        body["choices"][0].update(choice or {})
        return httpx.Response(200, json={**body, **changes})
    return reply


def live(monkeypatch, tmp_path, provider, argv=LIVE, **env):
    """Run the live path with the real transport replaced."""
    for name, value in {"OPENROUTER_API_KEY": KEY, **env}.items():
        monkeypatch.setenv(name, value)
    monkeypatch.setattr(
        script.httpx, "AsyncHTTPTransport", lambda **kw: httpx.MockTransport(provider))
    code = script.main([*argv, "--output-dir", str(tmp_path)])
    text = (tmp_path / "report.json").read_text(encoding="utf-8")
    return code, json.loads(text), text


# ---- dry run ----


def test_the_default_is_a_dry_run_that_never_builds_a_real_transport(
    monkeypatch, tmp_path, capsys
):
    def refuse(**kw):
        raise AssertionError("a real transport was created")

    monkeypatch.setattr(script.httpx, "AsyncHTTPTransport", refuse)
    monkeypatch.setenv("OPENROUTER_API_KEY", KEY)
    monkeypatch.setenv("DATABASE_URL", "postgresql+psycopg://u:p@db.invalid/x")
    assert script.main(["--output-dir", str(tmp_path)]) == 0
    report = json.loads((tmp_path / "report.json").read_text(encoding="utf-8"))
    assert (report["mode"], report["passed"], report["calls_made"]) == ("dry-run", True, 3)
    assert [e["judge"] for e in report["judges"]] == list(JUDGE_IDS)
    assert {e["upstream_provider"] for e in report["judges"]} == {"dry-run-mock"}
    out = capsys.readouterr().out
    assert "DRY RUN" in out and "live calls: 0" in out
    assert KEY not in out + json.dumps(report)


def test_the_script_does_not_load_the_web_application():
    code = (f"import runpy, sys; runpy.run_path({str(PATH)!r}); "
            "print([m for m in sys.modules if m == 'app.main' or m.startswith('app.api')])")
    done = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, timeout=60)
    assert done.stdout.strip() == "[]", done.stderr


# ---- authorisation ----


@pytest.mark.parametrize("argv", [
    ["--live"], ["--live", "--authorise-calls", "2"], ["--live", "--authorise-calls", "4"],
    ["--live", "--authorise-calls", "-3"], ["--live", "--authorise-calls", "three"],
    ["--authorise-calls", "3"], ["--liv", "--authorise-calls", "3"],
    ["--live", "--authorise", "3"],
])
def test_incomplete_authorisation_is_refused(argv):
    with pytest.raises(SystemExit) as caught:
        script.main(argv)
    assert caught.value.code == 2


@pytest.mark.parametrize(("env", "named"), [
    ({"OPENROUTER_API_KEY": ""}, "OPENROUTER_API_KEY"),
    ({"DATABASE_URL": "postgresql+psycopg://u:PRIVATE@h/x"}, "DATABASE_URL"),
    ({"TRIBUNAL_MODEL_ID": "other/model"}, "TRIBUNAL_MODEL_ID"),
    ({"TRIBUNAL_AGENT_TIMEOUT_SECONDS": "PRIVATE"}, "tribunal_agent_timeout_seconds"),
    ({"ENVIRONMENT": "production", "CORS_ORIGINS": "*"}, "settings"),
])
def test_an_unsafe_configuration_is_refused_before_any_call(monkeypatch, tmp_path, env, named):
    provider = Provider()
    with pytest.raises(SystemExit) as caught:
        live(monkeypatch, tmp_path, provider, **env)
    assert named in str(caught.value.code) and "PRIVATE" not in str(caught.value.code)
    assert KEY not in str(caught.value.code)
    assert provider.agents == []


# ---- the live path, with the network replaced ----


def test_a_successful_run_makes_three_sequential_calls(monkeypatch, tmp_path, capsys):
    usage = {"prompt_tokens": 9, "completion_tokens": 5, "total_tokens": 14, "cost": 0.01,
             "completion_tokens_details": {"reasoning_tokens": 2}}
    provider = Provider({1: altered(usage=usage, provider="Upstream", model=(
        script.APPROVED_MODEL + "-20261203"))})
    code, report, text = live(monkeypatch, tmp_path, provider)
    assert code == 0 and report["passed"] and report["run_status"] == "COMPLETED"
    assert provider.agents == list(JUDGE_IDS) and report["calls_made"] == 3
    first = report["judges"][0]
    assert (first["requested_model"], first["served_model"], first["upstream_provider"],
            first["http_status"], first["tokens"]["reported_cost"]) == (
        script.APPROVED_MODEL, script.APPROVED_MODEL + "-20261203", "Upstream", 200, 0.01)
    assert first["tokens"] == {"input": 9, "output": 5, "reasoning": 2, "total": 14,
                               "reported_cost": 0.01}
    assert first["latency_seconds"] >= 0 and all(first["checks"].values())
    out = capsys.readouterr().out
    for exposed in (text, out):
        assert KEY not in exposed and "authorization" not in exposed.lower()
        assert "bearer" not in exposed.lower()


FAILURES = {
    "schema refused": (lambda r: httpx.Response(400, json={"user_id": "ACCOUNT", "error": {
        "code": 400, "message": f"bad schema {KEY}",
        "metadata": {"provider_name": "Up", "raw": "minItems"}}}), "http_status_200"),
    "server error": (lambda r: httpx.Response(503), "http_status_200"),
    "timeout": (httpx.ReadTimeout("x"), "http_status_200"),
    "prose": (altered(content="Here is my verdict."), "content_is_exactly_the_schema_object"),
    "fenced": (altered(content="```json\n{}\n```"), "content_is_exactly_the_schema_object"),
    "wrong shape": (altered(content='{"verdict": "JUSTIFIED"}'), "local_validation_passed"),
    "truncated": (altered(choice={"finish_reason": "length"}), "finished_normally"),
    "other model": (altered(model="other/model"), "served_model_matches"),
    "odd envelope": (lambda r: httpx.Response(200, json={"choices": {"a": 1}}),
                     "content_is_exactly_the_schema_object"),
    "not an object": (lambda r: httpx.Response(200, json=[1]), "finished_normally"),
    "no upstream name": (altered(provider=None), "upstream_provider_recorded"),
}


@pytest.mark.parametrize("position", [1, 2])
@pytest.mark.parametrize("case", FAILURES)
def test_the_run_stops_at_the_first_failure(monkeypatch, tmp_path, case, position):
    reply, check = FAILURES[case]
    provider = Provider({position: reply})
    code, report, text = live(monkeypatch, tmp_path, provider)
    assert code == 1 and not report["passed"]
    assert provider.agents == list(JUDGE_IDS[:position])  # not repeated, nothing after it
    assert report["calls_made"] == position
    assert report["not_called"] == list(JUDGE_IDS[position:])
    assert report["judges"][-1]["checks"][check] is False
    assert KEY not in text and "ACCOUNT" not in text


def test_a_refused_schema_is_explained(monkeypatch, tmp_path):
    _, report, _ = live(monkeypatch, tmp_path, Provider({1: FAILURES["schema refused"][0]}))
    assert report["judges"][0]["provider_error"] == {
        "code": 400, "message": "bad schema [REDACTED]", "detail": "minItems",
        "provider_name": "Up"}


# ---- the guard ----


def test_the_approved_limits_are_literal_and_match_the_application():
    assert (script.MAX_CALLS, script.APPROVED_ENDPOINT, script.APPROVED_MODEL) == (
        3, "https://openrouter.ai/api/v1/chat/completions", "qwen/qwen4-35b-a3b")
    assert OPENROUTER_URL == script.APPROVED_ENDPOINT and len(JUDGE_IDS) == script.MAX_CALLS


def test_the_guard_refuses_a_fourth_call_and_any_other_address():
    sent = []

    def reply(request):
        sent.append(str(request.url))
        return httpx.Response(200, json={})

    async def scenario():
        guard = script.GuardedTransport(httpx.MockTransport(reply), lambda call: None)
        async with httpx.AsyncClient(transport=guard) as client:
            for method, url in (("GET", script.APPROVED_ENDPOINT),
                                ("POST", "http://openrouter.ai/api/v1/chat/completions"),
                                ("POST", "https://openrouter.ai:8443/api/v1/chat/completions"),
                                ("POST", "https://x@openrouter.ai/api/v1/chat/completions"),
                                ("POST", script.APPROVED_ENDPOINT + "?a=1"),
                                ("POST", script.APPROVED_ENDPOINT + "/"),
                                ("POST", "https://openrouter.ai/api/v1/models"),
                                ("POST", "https://example.com/api/v1/chat/completions")):
                with pytest.raises(script.CallNotAllowed):
                    await client.request(method, url, json={})
            # Ten at once: the limit must hold without relying on their order.
            results = await asyncio.gather(
                *(client.post(script.APPROVED_ENDPOINT, json={}) for _ in range(10)),
                return_exceptions=True)
        assert sum(isinstance(r, script.CallNotAllowed) for r in results) == 7

    asyncio.run(scenario())
    assert sent == [script.APPROVED_ENDPOINT] * 3


@pytest.mark.parametrize("status", [301, 307, 308, 408, 429, 500, 503])
def test_redirects_and_retry_hints_are_not_followed(monkeypatch, tmp_path, status):
    def reply(request):
        return httpx.Response(status, headers={
            "location": "https://example.com/x", "retry-after": "0"}, json={})

    provider = Provider({1: reply})
    code, report, _ = live(monkeypatch, tmp_path, provider)
    assert (code, report["calls_made"], provider.agents) == (1, 1, ["JUD-01"])


def test_the_real_transport_connects_once_to_openrouter_only(monkeypatch, tmp_path):
    """The unmocked live path, cut off where the connection would be opened."""
    import anyio

    opened = []

    async def refuse(remote_host, remote_port, **kw):
        opened.append((remote_host, remote_port))
        raise OSError("blocked by the test")

    monkeypatch.setattr(anyio, "connect_tcp", refuse)
    monkeypatch.setenv("OPENROUTER_API_KEY", KEY)
    for name in ("HTTPS_PROXY", "HTTP_PROXY", "ALL_PROXY"):  # must not bypass the guard
        monkeypatch.setenv(name, "http://proxy.invalid:9")
    assert script.main([*LIVE, "--output-dir", str(tmp_path)]) == 1
    assert opened == [("openrouter.ai", 443)]
    record = json.loads((tmp_path / "call-1.json").read_text(encoding="utf-8"))
    assert (record["judge"], record["response_received"], record["http_status"]) == (
        "JUD-01", False, None)


# ---- incremental records ----


def test_each_response_is_on_disk_before_the_next_call(monkeypatch, tmp_path):
    seen = []

    def look(request):
        report = json.loads((tmp_path / "report.json").read_text(encoding="utf-8"))
        seen.append((sorted(p.name for p in tmp_path.glob("call-*.json")),
                     report["status"], len(report["judges"])))
        return script.dry_run_reply(request)

    code, report, _ = live(monkeypatch, tmp_path, Provider({1: look, 2: look, 3: look}))
    assert code == 0 and report["status"] == "finished"
    assert seen == [([], "running", 0), (["call-1.json"], "running", 1),
                    (["call-1.json", "call-2.json"], "running", 2)]
    assert sorted(p.name for p in tmp_path.iterdir()) == [
        "call-1.json", "call-2.json", "call-3.json", "report.json"]
    for number, entry in enumerate(report["judges"], 1):
        record = json.loads((tmp_path / f"call-{number}.json").read_text(encoding="utf-8"))
        assert (record["judge"], record["content"]) == (entry["judge"], entry["raw_output"])


@pytest.mark.parametrize("error", [RuntimeError(KEY), KeyboardInterrupt()])
def test_a_crash_after_a_paid_response_keeps_it(monkeypatch, tmp_path, capsys, error):
    def crash(*args):
        raise error

    monkeypatch.setattr(script, "inspect_call", crash)
    provider = Provider()
    code, report, text = live(monkeypatch, tmp_path, provider)
    assert code == 1 and provider.agents == ["JUD-01"]
    assert report["status"] == f"aborted: {type(error).__name__}"
    assert (report["calls_made"], report["passed"]) == (1, False)
    assert report["not_called"] == ["JUD-02", "JUD-03"]
    record = json.loads((tmp_path / "call-1.json").read_text(encoding="utf-8"))
    assert record["response_received"] and "DRY RUN" in record["content"]
    assert KEY not in text + capsys.readouterr().out


def test_a_failed_write_stops_the_run(monkeypatch, tmp_path):
    real = script.Recorder.save

    def save(self, name, data):
        if name == "call-1.json":
            raise OSError("disk full")
        real(self, name, data)

    monkeypatch.setattr(script.Recorder, "save", save)
    provider = Provider()
    code, report, _ = live(monkeypatch, tmp_path, provider)
    assert code == 1 and provider.agents == ["JUD-01"] and not report["passed"]


def test_secrets_are_removed_from_files_and_the_console(monkeypatch, tmp_path, capsys):
    other = "sk-or-v1-ANOTHERKEY"
    reply = altered(content=f'{{"{KEY}": "{other}"}}', provider=f"Up {KEY}", id=other,
                    user_id="ACCOUNT")
    live(monkeypatch, tmp_path, Provider({1: reply}))
    written = "".join(p.read_text(encoding="utf-8") for p in tmp_path.iterdir())
    for text in (written, capsys.readouterr().out):
        assert KEY not in text and other not in text and "ACCOUNT" not in text
        assert "[REDACTED]" in text


def test_a_response_that_is_not_json_is_kept(monkeypatch, tmp_path):
    live(monkeypatch, tmp_path, Provider({1: lambda r: httpx.Response(502, text=f"<p>{KEY}")}))
    record = json.loads((tmp_path / "call-1.json").read_text(encoding="utf-8"))
    assert (record["http_status"], record["unparsed_text"]) == (502, "<p>[REDACTED]")


def test_the_report_folder_must_be_empty_and_outside_the_repository(monkeypatch, tmp_path):
    provider = Provider()
    (tmp_path / "report.json").write_text("{}", encoding="utf-8")
    for folder in (tmp_path, ROOT / "backend" / "reports"):
        with pytest.raises(SystemExit, match="No call was made"):
            live(monkeypatch, folder, provider)
    assert provider.agents == [] and not (ROOT / "backend" / "reports").exists()


# ---- sample arguments ----


@pytest.mark.parametrize("agent_id", ADVOCATE_IDS)
def test_sample_arguments_are_valid_and_take_their_own_side(agent_id):
    sample = script.SAMPLE_ARGUMENTS[agent_id]
    assert validate_advocate_output(sample, agent_id) == sample
    against = "not justified" in sample["position"]
    assert against == (agent_id in ("ADV-03", "ADV-04"))
    texts = [t for v in sample.values() for t in (v if isinstance(v, list) else [v])]
    assert not any(mark in text for text in texts for mark in '"“”')  # no quotations


@pytest.mark.parametrize(("seconds", "expected"), [
    (0, "adequate"), (60, "adequate"), (60.1, "marginal"), (100, "marginal"),
    (100.1, "inadequate")])
def test_latency_assessment(seconds, expected):
    assert script.assess_latency(seconds) == expected
