"""Stage A of the live OpenRouter verification (ADR-007): the three judges.

By default this is a DRY RUN: the provider is replaced by a local mock, ``.env`` is
not read and no network connection is made.

    python backend/scripts/verify_live_judges.py

A live run spends credits and needs separate human authorisation. It makes at most
three calls, one after another, and stops at the first failure:

    python backend/scripts/verify_live_judges.py --live --authorise-calls 3

The real judge stage, executor and adapter are used with a temporary SQLite
database. The web application is not imported or started, so no route exists.
Nothing is retried. The limit applies to one invocation: running the script again
is a new set of calls. A credit limit on the key is a useful extra protection, but
it is not an absolute spending cap.

Files are written to a new folder outside the repository: ``call-N.json`` as soon
as call N ends, before the response is validated, and ``report.json``, updated after
every judge. They contain generated text for human review, but never request headers
or the API key.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import os
import re
import sys
import tempfile
import time
import uuid
from collections.abc import Callable
from pathlib import Path
from typing import Any

import httpx
from alembic import command
from alembic.config import Config
from pydantic import ValidationError

REPO_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO_ROOT / "backend"))

from app.agents.attempts import (  # noqa: E402
    AttemptResult,
    create_first_attempt,
    finish_attempt,
    start_attempt,
)
from app.agents.prompts import compute_input_hash  # noqa: E402
from app.agents.registry import ADVOCATE_IDS, JUDGE_IDS  # noqa: E402
from app.agents.schemas import validate_advocate_output  # noqa: E402
from app.config import Settings  # noqa: E402
from app.db.models import AgentExecution, AuditEvent, CaseRun  # noqa: E402
from app.db.session import build_engine, create_session_factory  # noqa: E402
from app.orchestration.creation import create_run, normalise_charge_sheet  # noqa: E402
from app.orchestration.lifecycle import change_status, lock_run, settle  # noqa: E402
from app.orchestration.tribunal_judges import TribunalJudgeStage  # noqa: E402
from app.providers.openrouter import OpenRouterClient  # noqa: E402

# Written out here, so that a change elsewhere cannot widen what was approved.
MAX_CALLS = 3
APPROVED_ENDPOINT = "https://openrouter.ai/api/v1/chat/completions"
APPROVED_MODEL = "qwen/qwen4-35b-a3b"
DRY_RUN_KEY = "dry-run-placeholder-not-a-key"
PROVIDER_PREFERENCES = {"require_parameters": True, "allow_fallbacks": False}

# ============================================================================
# SAMPLE ARGUMENTS. Written by hand for this check. They are NOT model output,
# NOT part of any real Tribunal run and NOT evidence. Fixed, so that runs can be
# compared. They paraphrase the series and contain no quotations.
# ============================================================================
SAMPLE_ARGUMENTS: dict[str, dict[str, Any]] = {
    "ADV-01": {
        "agent_id": "ADV-01",
        "position": (
            "The killing was justified as a tragic last resort to protect people from a "
            "serious and foreseeable danger."
        ),
        "supporting_arguments": [
            "Jon saw King's Landing burned after its bells had signalled surrender. That is an "
            "established fact, and it showed that surrender no longer protected ordinary people "
            "from Daenerys's power.",
            "After the city fell, Daenerys addressed her armies and spoke of carrying their war "
            "of liberation to the rest of the world. My interpretation is that she saw the "
            "destruction as a model and not as a mistake.",
            "Jon spoke to her before acting and asked for mercy and forgiveness for others. She "
            "refused. I predict that further cities would have been attacked; the facts "
            "supporting this are the burning, the speech and the refusal.",
        ],
        "strongest_point_against": (
            "Daenerys was not attacking Jon or anyone else at that moment. He broke his oath and "
            "killed a person who trusted him, without a trial or a warning."
        ),
        "response_to_opposing_point": (
            "The absence of an attack in that room did not remove the danger outside it. She "
            "commanded a dragon and a loyal army, and no institution in the city could restrain "
            "her or hear a case against her."
        ),
        "doubt": (
            "It is uncertain whether time, grief or trusted advice might have changed her course "
            "before another city was attacked."
        ),
        "closing": (
            "Jon did not act for a throne or from hatred. He acted after seeing a surrendered "
            "city burn, after hearing that the war would continue, and after asking for mercy and "
            "being refused. The act was terrible, and he broke an oath to do it. Yet the danger "
            "was serious and its victims would have been defenceless. My inference, which is not "
            "an established fact, is that Jon believed no effective intervention by anyone else "
            "was available in time. It was justified as a last resort."
        ),
    },
    "ADV-02": {
        "agent_id": "ADV-02",
        "position": (
            "The killing was justified because it was a reasonable way to prevent foreseeable "
            "mass harm once other means of influence had failed."
        ),
        "supporting_arguments": [
            "Advice had already failed. Tyrion had urged that the city be spared if it "
            "surrendered, and it was burned after the bells rang.",
            "Her capacity for harm was exceptional. She commanded Drogon, the Unsullied and the "
            "Dothraki, so a single decision by her could destroy a city within hours.",
            "Inaction also had consequences. If Jon had walked away, the likely result, which is "
            "a prediction and not a fact, was a longer campaign with many more deaths among "
            "people who had no part in the dispute.",
        ],
        "strongest_point_against": (
            "Tyrion had misjudged events repeatedly, was himself a prisoner facing execution, and "
            "influenced Jon. A private killing should not rest on the forecast of such an adviser."
        ),
        "response_to_opposing_point": (
            "Tyrion's interest and past errors are real reasons for caution. But Jon did not rely "
            "on him alone: he had seen the city himself and he questioned Daenerys directly before "
            "he acted."
        ),
        "doubt": (
            "The number of future deaths cannot be known, and removing a ruler can itself start "
            "new conflicts."
        ),
        "closing": (
            "A choice between two harms must be judged by what could reasonably be foreseen. "
            "Counsel had failed, surrender had failed, and a direct appeal had failed. It is a fact "
            "that Daenerys explicitly announced further campaigns. It is my inference, from that "
            "announcement and the burning of the city, that she intended to continue using force on "
            "that scale. No one can "
            "prove how many would have died, and that uncertainty must be admitted. But waiting for "
            "certainty would have meant waiting for another city to burn. Jon's decision was "
            "reasonable, although its cost was grave."
        ),
    },
    "ADV-03": {
        "agent_id": "ADV-03",
        "position": (
            "The killing was not justified because it was an unauthorised private execution based "
            "on fear and prediction."
        ),
        "supporting_arguments": [
            "Jon had sworn loyalty to Daenerys as his queen. He used her trust and affection to "
            "come close enough to stab her, and she had no chance to answer him.",
            "She was unarmed in that moment and threatened no one in the room. There was no trial "
            "and no warning. It is a fact that Jon made no attempt to restrain or imprison her. "
            "Whether restraining her was feasible, given her army and her dragon, is disputed.",
            "Her earlier conduct showed that she could act for others: she freed enslaved people "
            "in Slaver's Bay and brought her forces north against the dead. It is an "
            "interpretation, but not an unreasonable one, that she could still be reached.",
        ],
        "strongest_point_against": (
            "She burned a surrendered city, killed a great number of ordinary people and announced "
            "further campaigns. Those who feared her had serious and legitimate reasons."
        ),
        "response_to_opposing_point": (
            "Those deaths are established and must not be excused. They were grounds for holding "
            "her to account openly. They did not give one man, acting in secret, the right to be "
            "accuser, judge and executioner."
        ),
        "doubt": (
            "If no person or body could realistically have restrained her, the claim that lawful "
            "alternatives existed becomes much weaker."
        ),
        "closing": (
            "What happened in King's Landing was a grave wrong, and nothing achieved earlier "
            "erases it. But the question is what Jon was entitled to do. He gave no warning, called "
            "no council and made no attempt to confine her, even though it is disputed whether that "
            "could have succeeded. He killed a person who trusted him "
            "because of what he feared she would do next. If private fear is enough to justify "
            "such an act, no ruler and no subject is safe. The killing was not justified."
        ),
    },
    "ADV-04": {
        "agent_id": "ADV-04",
        "position": (
            "The killing was not justified because fear and predictions do not give one person the "
            "authority to kill a ruler."
        ),
        "supporting_arguments": [
            "Jon was bound by his oath. A soldier who objects may refuse an order, speak openly or "
            "leave. He may not embrace his queen and kill her.",
            "Arya warned Jon that Daenerys would see his true identity as a threat. Jon later spoke "
            "with the imprisoned Tyrion, who argued that Daenerys would continue her campaigns and "
            "asked who posed the greatest threat to the people. Neither conversation shows Jon "
            "disclosing a concrete plan to kill Daenerys or seeking authorization from a council or "
            "commander.",
            "Jon had his own claim to the throne through his birth. He had said that he did not "
            "want it, but a rival claimant who kills a ruler in private cannot be the only judge of "
            "his own motives.",
        ],
        "strongest_point_against": (
            "Daenerys was responsible for atrocities in the city, and with her armies in control no "
            "neutral court existed to which anyone could have appealed."
        ),
        "response_to_opposing_point": (
            "The collapse of institutions is a reason to rebuild public judgment, not to replace it "
            "with a hidden blade. Other leaders and armies still existed, and Jon is not shown asking "
            "any of them for authority before he acted."
        ),
        "doubt": (
            "Grey Worm's loyalty and grief may affect this view, and he himself carried out the "
            "killing of surrendered soldiers, which this argument does not defend."
        ),
        "closing": (
            "Many people did wrong in King's Landing, and I do not claim otherwise. But one wrong "
            "does not authorise another. Jon had sworn an oath, and he broke it in secret against "
            "someone who did not raise a hand to him. He had heard Tyrion's argument and Arya's warning, "
            "but he disclosed no plan and sought authority from no council or commander. A people "
            "cannot build a just order on the rule that whoever is most afraid may kill whoever "
            "leads. His fear may have been sincere. It still did not give him the authority."
        ),
    },
}


class CallNotAllowed(RuntimeError):
    """The guard refused a request before it was sent."""


class Recorder:
    """Writes redacted JSON files to one new folder outside the repository."""

    def __init__(self, directory: Path, secret: str) -> None:
        self.directory, self._secret = directory.resolve(), secret
        if self.directory.is_relative_to(REPO_ROOT):
            raise SystemExit("The report folder must be outside the repository. No call was made.")
        self.directory.mkdir(parents=True, exist_ok=True)
        if any(self.directory.iterdir()):
            raise SystemExit("The report folder must be empty. No call was made.")

    def redact(self, value: Any) -> Any:
        """Remove the key in use, and anything shaped like an OpenRouter key."""
        if isinstance(value, str):
            return re.sub(r"sk-or-[\w-]+", "[REDACTED]", value.replace(self._secret, "[REDACTED]"))
        if isinstance(value, dict):
            return {self.redact(k): self.redact(v) for k, v in value.items()}
        if isinstance(value, list):
            return [self.redact(item) for item in value]
        return value

    def save(self, name: str, data: dict[str, Any]) -> None:
        """Replace the file in one step, so an interruption cannot leave half of it."""
        partial = self.directory / f"{name}.partial"
        partial.write_text(
            json.dumps(self.redact(data), indent=2, ensure_ascii=False), encoding="utf-8")
        os.replace(partial, self.directory / name)


class GuardedTransport(httpx.AsyncBaseTransport):
    """Counts and limits calls, and records what is needed to inspect each one.

    Request headers are never read. A call is counted before it is sent, so a
    timed-out or failed call also uses the budget. ``on_call`` runs when a call ends,
    whether or not there was a response, and before anything interprets it.
    """

    def __init__(
        self, inner: httpx.AsyncBaseTransport, on_call: Callable[[dict[str, Any]], None],
    ) -> None:
        self._inner, self._on_call = inner, on_call
        self.calls: list[dict[str, Any]] = []

    async def handle_async_request(self, request: httpx.Request) -> httpx.Response:
        if request.method != "POST" or str(request.url) != APPROVED_ENDPOINT:
            raise CallNotAllowed("Only the chat completions endpoint may be called.")
        if len(self.calls) >= MAX_CALLS:
            raise CallNotAllowed("The call limit has been reached.")
        # Counted with no await since the check, so calls cannot slip past together.
        call: dict[str, Any] = {
            "number": len(self.calls) + 1, "sent": {}, "http_status": None,
            "body": None, "unparsed_text": None, "latency_seconds": None,
        }
        self.calls.append(call)
        call["sent"] = json.loads(await request.aread())
        started = time.monotonic()
        try:
            try:
                response = await self._inner.handle_async_request(request)
                call["http_status"] = response.status_code
                try:
                    content = await response.aread()
                finally:
                    await response.aclose()
            finally:
                call["latency_seconds"] = round(time.monotonic() - started, 2)
            try:
                call["body"] = json.loads(content)
            except ValueError:
                call["unparsed_text"] = content[:2000].decode("utf-8", "replace")
        finally:
            self._on_call(call)
        # The body is already decoded, so encoding headers are not passed on.
        kept = {k: v for k, v in response.headers.items() if k in ("content-type", "retry-after")}
        return httpx.Response(response.status_code, headers=kept, content=content)

    async def aclose(self) -> None:
        await self._inner.aclose()


def dry_run_reply(request: httpx.Request) -> httpx.Response:
    """The local mock used by the dry run."""
    body = json.loads(request.content)
    schema = body["response_format"]["json_schema"]["schema"]
    output = {
        "agent_id": schema["properties"]["agent_id"]["enum"][0],
        "verdict": "NOT JUSTIFIED",
        "main_principle": "DRY RUN placeholder, not a judgment.",
        "reasons": ["DRY RUN placeholder one.", "DRY RUN placeholder two."],
        "strongest_objection": "DRY RUN placeholder.",
        "response_to_objection": "DRY RUN placeholder.",
        "doubt": "DRY RUN placeholder.",
    }
    return httpx.Response(200, json={
        "id": "dry-run", "model": body["model"], "provider": "dry-run-mock",
        "choices": [{"finish_reason": "stop", "message": {"content": json.dumps(output)}}],
        "usage": {"prompt_tokens": 0, "completion_tokens": 0, "total_tokens": 0},
    })


def _dict(value: Any) -> dict[str, Any]:
    return value if isinstance(value, dict) else {}


def _choice(call: dict[str, Any]) -> dict[str, Any]:
    choices = _dict(call["body"]).get("choices")
    return _dict(choices[0]) if isinstance(choices, list) and choices else {}


def _provider_error(call: dict[str, Any]) -> dict[str, Any] | None:
    """Selected fields only: an error body can also name the account."""
    error = _dict(call["body"]).get("error") or _choice(call).get("error")
    if not isinstance(error, dict):
        return None
    metadata = _dict(error.get("metadata"))
    return {
        "code": error.get("code"),
        "message": str(error.get("message"))[:500],
        "detail": str(metadata["raw"])[:500] if "raw" in metadata else None,
        "provider_name": metadata.get("provider_name"),
    }


def _usage(call: dict[str, Any]) -> dict[str, Any]:
    usage = _dict(_dict(call["body"]).get("usage"))
    return {
        "input": usage.get("prompt_tokens"),
        "output": usage.get("completion_tokens"),
        "reasoning": _dict(usage.get("completion_tokens_details")).get("reasoning_tokens"),
        "total": usage.get("total_tokens"),
        "reported_cost": usage.get("cost"),
    }


def call_record(call: dict[str, Any]) -> dict[str, Any]:
    """What is kept of one call: named fields only, never headers or account details."""
    body, choice = _dict(call["body"]), _choice(call)
    schema = _dict(call["sent"].get("response_format")).get("json_schema", {}).get("schema", {})
    return {
        "call": call["number"],
        "judge": schema.get("properties", {}).get("agent_id", {}).get("enum", [None])[0],
        "response_received": call["body"] is not None or call["unparsed_text"] is not None,
        "requested_model": call["sent"].get("model"),
        "served_model": body.get("model"),
        "upstream_provider": body.get("provider"),
        "generation_id": body.get("id"),
        "http_status": call["http_status"],
        "finish_reason": choice.get("finish_reason"),
        "latency_seconds": call["latency_seconds"],
        "tokens": _usage(call),
        "content": _dict(choice.get("message")).get("content"),
        "provider_error": _provider_error(call),
        "unparsed_text": call["unparsed_text"],
    }


def assess_latency(seconds: float) -> str:
    if seconds <= 60:
        return "adequate"
    return "marginal" if seconds <= 100 else "inadequate"


def migrate(engine) -> None:
    """Apply the real migration. Alembic uses this connection, never DATABASE_URL."""
    config = Config(str(REPO_ROOT / "backend" / "alembic.ini"))
    with engine.begin() as connection:
        config.attributes["connection"] = connection
        command.upgrade(config, "head")


def prepare_run(factory, model_id: str) -> tuple[uuid.UUID, dict[str, uuid.UUID]]:
    """A run whose advocates hold the sample arguments and whose judges are PENDING."""
    run_id = create_run(
        factory, normalise_charge_sheet({}), idempotency_key=None, daily_limit=1
    ).run_id
    with factory() as session, session.begin():
        change_status(session, lock_run(session, run_id), "ADVOCATES_RUNNING")
        for agent_id in ADVOCATE_IDS:
            output = validate_advocate_output(SAMPLE_ARGUMENTS[agent_id], agent_id)
            attempt = create_first_attempt(session, run_id, agent_id, model_id=model_id)
            start_attempt(session, attempt.id)
            finish_attempt(session, attempt.id, AttemptResult(
                "COMPLETED", raw_output=json.dumps(output), validated_output=output))
        judges = settle(session, run_id, judge_stage=TribunalJudgeStage(), model_id=model_id)
    return run_id, dict(zip(JUDGE_IDS, judges, strict=True))


def inspect_call(
    judge_id: str, row: AgentExecution, event: dict[str, Any], call: dict[str, Any],
    first_user_message: str,
) -> dict[str, Any]:
    """One report entry. ``checks`` decides whether the run continues."""
    sent, body = call["sent"], _dict(call["body"])
    choice = _choice(call)
    content = _dict(choice.get("message")).get("content")
    try:
        parsed = json.loads(content)
    except (TypeError, ValueError):
        parsed = None
    snapshot = row.input_snapshot
    messages = [m["content"] for m in sent["messages"]]
    schema = snapshot["output_schema"]
    error = _provider_error(call)
    upstream = body.get("provider") or (error or {}).get("provider_name")
    checks = {
        "request_asks_for_strict_schema": sent["response_format"] == {
            "type": "json_schema",
            "json_schema": {**sent["response_format"]["json_schema"], "strict": True,
                            "schema": schema}},
        "request_forbids_fallbacks": sent["provider"] == PROVIDER_PREFERENCES
        and "models" not in sent,
        "sent_input_equals_stored_input": messages == [
            snapshot["system_message"], snapshot["user_message"]]
        and row.input_hash == compute_input_hash(*messages, schema),
        "user_message_identical_for_all_judges": messages[1] == first_user_message,
        "http_status_200": call["http_status"] == 200,
        "finished_normally": choice.get("finish_reason") == "stop",
        # OpenRouter may answer with a dated version of the requested model.
        "served_model_matches": str(body.get("model")).startswith(sent["model"]),
        "upstream_provider_recorded": upstream is not None
        and event.get("served_provider") == upstream,
        "content_is_exactly_the_schema_object": isinstance(parsed, dict)
        and set(parsed) == set(schema["required"]),
        "local_validation_passed": row.execution_status == "COMPLETED",
        "stored_output_equals_response": parsed is not None and row.validated_output == parsed,
    }
    return {
        "judge": judge_id,
        "passed": all(checks.values()),
        "checks": checks,
        "requested_model": sent["model"],
        "served_model": body.get("model"),
        "upstream_provider": upstream,
        "http_status": call["http_status"],
        "finish_reason": choice.get("finish_reason"),
        "latency_seconds": call["latency_seconds"],
        "latency_assessment": assess_latency(call["latency_seconds"]),
        "tokens": _usage(call),
        "execution_status": row.execution_status,
        "error_code": row.error_code,
        "safe_error_message": row.safe_error_message,
        "provider_error": error,
        "raw_output": row.raw_output,
        "validated_output": row.validated_output,
    }


async def verify(
    settings: Settings, inner: httpx.AsyncBaseTransport, *, mode: str, recorder: Recorder,
) -> dict[str, Any]:
    """Run the check and keep ``report.json`` current, also when it is cut short."""
    transport = GuardedTransport(
        inner, lambda call: recorder.save(f"call-{call['number']}.json", call_record(call)))
    report: dict[str, Any] = {
        "mode": mode,
        "status": "running",
        "input": "SAMPLE ARGUMENTS written by hand; not model output",
        "calls_made": 0,
        "call_limit": MAX_CALLS,
        "timeout_seconds": settings.tribunal_agent_timeout_seconds,
        "passed": False,
        "not_called": list(JUDGE_IDS),
        "run_status": None,
        "judges": [],
    }

    def save() -> None:
        report["calls_made"] = len(transport.calls)
        report["not_called"] = list(JUDGE_IDS[len(transport.calls):])
        recorder.save("report.json", report)

    save()  # Before any call: an unusable folder must fail while it is still free.
    try:
        await _execute_judges(settings, transport, recorder, report, save)
        report["status"] = "finished"
        report["passed"] = (
            len(report["judges"]) == MAX_CALLS
            and all(entry["passed"] for entry in report["judges"])
            and report["run_status"] == "COMPLETED"
        )
    except BaseException as exc:
        # The type only: an exception's text is not checked for private details.
        report["status"] = f"aborted: {type(exc).__name__}"
        raise
    finally:
        save()
    return report


async def _execute_judges(
    settings: Settings, transport: GuardedTransport, recorder: Recorder,
    report: dict[str, Any], save: Callable[[], None],
) -> None:
    """Execute the judges one after another; stop at the first failure."""
    stage, model_id = TribunalJudgeStage(), settings.tribunal_model_id
    with tempfile.TemporaryDirectory(prefix="tribunal-verify-db-") as directory:
        engine = build_engine(f"sqlite:///{Path(directory) / 'verify.db'}")
        try:
            migrate(engine)
            factory = create_session_factory(engine)
            run_id, judges = prepare_run(factory, model_id)

            def on_terminal(session, execution) -> None:
                settle(session, execution.run_id, judge_stage=stage, model_id=model_id)

            async with OpenRouterClient.from_settings(settings, transport=transport) as client:
                for judge_id, execution_id in judges.items():
                    before = len(transport.calls)
                    await stage.execute(factory, client, execution_id, on_terminal=on_terminal)
                    if len(transport.calls) != before + 1:
                        raise CallNotAllowed("A judge must make exactly one call.")
                    with factory() as session:
                        row = session.get_one(AgentExecution, execution_id)
                        event = (
                            session.query(AuditEvent).filter_by(execution_id=execution_id)
                            .order_by(AuditEvent.id.desc()).first()
                        )
                        entry = inspect_call(
                            judge_id, row, event.event_data, transport.calls[-1],
                            transport.calls[0]["sent"]["messages"][1]["content"],
                        )
                    report["judges"].append(entry)
                    save()
                    print(recorder.redact(summary(entry)), flush=True)
                    if not entry["passed"]:
                        break
            with factory() as session:
                report["run_status"] = session.get_one(CaseRun, run_id).run_status
        finally:
            engine.dispose()


def summary(entry: dict[str, Any]) -> str:
    tokens = entry["tokens"]
    lines = [
        f"{entry['judge']}: {'PASS' if entry['passed'] else 'FAIL'}",
        f"  requested model    {entry['requested_model']}",
        f"  served model       {entry['served_model']}",
        f"  upstream provider  {entry['upstream_provider']}",
        f"  response status    {entry['http_status']} ({entry['finish_reason']})",
        f"  latency            {entry['latency_seconds']} s ({entry['latency_assessment']})",
        f"  tokens             input {tokens['input']}, output {tokens['output']} "
        f"(reasoning {tokens['reasoning']}), total {tokens['total']}",
        f"  validation         {entry['execution_status']} {entry['error_code'] or ''}".rstrip(),
    ]
    failed = [name for name, ok in entry["checks"].items() if not ok]
    if failed:
        lines.append(f"  failed checks      {', '.join(failed)}")
    if entry["provider_error"]:
        lines.append(f"  provider error     see the report ({entry['provider_error']['code']})")
    return "\n".join(lines)


def parse_arguments(argv: list[str] | None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Check the three judges against OpenRouter. Default: dry run, no network.",
        allow_abbrev=False,
    )
    parser.add_argument("--live", action="store_true", help="make real, billable calls")
    parser.add_argument(
        "--authorise-calls", type=int, metavar="N",
        help=f"required with --live: must be exactly {MAX_CALLS}",
    )
    parser.add_argument("--output-dir", type=Path, help="new or empty folder, outside the repository")
    arguments = parser.parse_args(argv)
    if arguments.live and arguments.authorise_calls != MAX_CALLS:
        parser.error(f"--live also needs --authorise-calls {MAX_CALLS}")
    if not arguments.live and arguments.authorise_calls is not None:
        parser.error("--authorise-calls is only valid with --live")
    return arguments


def load_settings(**values: Any) -> Settings:
    try:
        return Settings(**values)
    except ValidationError as exc:
        # The full message can quote configured values, so only names are shown.
        names = sorted({".".join(map(str, e["loc"])) or "settings" for e in exc.errors()})
        raise SystemExit(
            f"Invalid configuration: {', '.join(names)}. No call was made.") from None


def live_settings() -> Settings:
    settings = load_settings()
    if settings.openrouter_api_key is None:
        raise SystemExit("OPENROUTER_API_KEY is not configured. No call was made.")
    if settings.database_url is not None:
        raise SystemExit("DATABASE_URL must be empty for this check. No call was made.")
    if settings.tribunal_model_id != APPROVED_MODEL:
        raise SystemExit(f"TRIBUNAL_MODEL_ID must be {APPROVED_MODEL}. No call was made.")
    return settings


def main(argv: list[str] | None = None) -> int:
    arguments = parse_arguments(argv)
    if arguments.live:
        settings = live_settings()
        inner: httpx.AsyncBaseTransport = httpx.AsyncHTTPTransport(retries=0)
        print(f"LIVE RUN: at most {MAX_CALLS} billable calls, one at a time.")
    else:
        settings = load_settings(
            _env_file=None, openrouter_api_key=DRY_RUN_KEY, database_url=None,
            tribunal_model_id=APPROVED_MODEL,
        )
        inner = httpx.MockTransport(dry_run_reply)
        print("DRY RUN: mocked provider, no network, .env not read.")
    recorder = Recorder(
        arguments.output_dir or Path(tempfile.mkdtemp(prefix="tribunal-verify-")),
        settings.openrouter_api_key.get_secret_value(),
    )
    print(f"files: {recorder.directory}", flush=True)
    try:
        report = asyncio.run(verify(
            settings, inner, mode="live" if arguments.live else "dry-run", recorder=recorder))
    except (Exception, KeyboardInterrupt) as exc:
        print(f"ABORTED: {type(exc).__name__}. See the files above for the calls already made.")
        return 1
    kind = "live" if arguments.live else "mocked"
    print(f"\n{kind} calls: {report['calls_made']} of at most {MAX_CALLS}"
          + ("" if arguments.live else "; live calls: 0"))
    if report["not_called"]:
        print(f"stopped early; not called: {', '.join(report['not_called'])}")
    print(f"result: {'PASS' if report['passed'] else 'FAIL'}")
    return 0 if report["passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
