"""Fakes shared by the orchestration and API tests. No network is used."""

import asyncio
import json
from contextlib import asynccontextmanager
from datetime import datetime, timezone

from sqlalchemy import select

from app.agents.attempts import (
    AttemptResult,
    add_attempt,
    add_execution_event,
    finish_attempt,
)
from app.agents.canonical import CANONICAL_CHARGE_SHEET, EVIDENCE_RULES
from app.agents.executor import AttemptOutcome
from app.agents.registry import ADVOCATE_IDS, JUDGE_IDS
from app.db.models import AgentExecution, AuditEvent, CaseRun
from app.orchestration.creation import create_run, normalise_charge_sheet
from app.orchestration.judge_stage import JudgeSetupError
from app.orchestration.lifecycle import latest_attempts
from app.orchestration.orchestrator import Orchestrator
from app.providers.errors import ProviderError, ProviderTimeoutError, ProviderUnavailableError
from app.providers.openrouter import ProviderResult

MODEL = "qwen/qwen4-35b-a3b"
PRIVATE_RAW = "PRIVATE-RAW-OUTPUT"
FAILURES = {
    "error": ProviderUnavailableError,
    "timeout": ProviderTimeoutError,
    "crash": lambda: RuntimeError("PRIVATE-CRASH-DETAIL"),
}


def advocate_output(agent_id):
    return {
        "agent_id": agent_id,
        "position": f"Position of {agent_id}.",
        "supporting_arguments": ["First.", "Second.", "Third."],
        "strongest_point_against": "Against.",
        "response_to_opposing_point": "Response.",
        "doubt": "Doubt.",
        "closing": "Closing.",
    }


class FakeClient:
    """A provider whose behaviour is chosen per agent.

    ``script[agent_id]`` lists the outcome of each call: "ok", "invalid" or a key
    of FAILURES; "ok" once exhausted. With ``gate`` set, every call waits for it.
    """

    def __init__(self, script=None, gate=None):
        self.script = {k: list(v) for k, v in (script or {}).items()}
        self.gate = gate
        self.calls, self.inputs = [], []
        self.active = self.peak = 0

    async def complete_json(self, system_message, user_message, json_schema, *, model_id=None):
        agent_id = json_schema["properties"]["agent_id"]["enum"][0]
        self.calls.append(agent_id)
        self.inputs.append((agent_id, system_message, user_message))
        self.active += 1
        self.peak = max(self.peak, self.active)
        try:
            if self.gate is not None:
                await self.gate.wait()
            outcome = self.script.get(agent_id) or ["ok"]
            step = outcome.pop(0)
            if step in FAILURES:
                raise FAILURES[step]()
            output = advocate_output(agent_id) if agent_id in ADVOCATE_IDS else {
                "agent_id": agent_id, "verdict": "JUSTIFIED"}
            if step == "invalid":
                output.pop("agent_id")
            return ProviderResult(
                request_id="r", requested_model=model_id, model=model_id, provider="Fake",
                parsed=output, raw_output=f"{PRIVATE_RAW} {json.dumps(output)}",
                finish_reason="stop",
                input_tokens=1, output_tokens=1, total_tokens=2,
            )
        finally:
            self.active -= 1


def judge_setup_error(session, execution):
    raise JudgeSetupError("PRIVATE-SETUP-DETAIL")


class FakeJudgeStage:
    """Stands in for the judge milestone. Its prompts are placeholders.

    With ``fail_for`` set, ``failure(session, execution)`` is called after that
    judge's row has been written, so a partial set of rows exists to roll back.
    """

    def __init__(self, fail_for=None, failure=judge_setup_error):
        self.fail_for, self.failure = fail_for, failure
        self.arguments = {}

    def create_first_attempt(self, session, run_id, agent_id, arguments, *, model_id):
        assert [a.agent_id for a in arguments] == list(ADVOCATE_IDS)
        self.arguments[agent_id] = arguments
        execution = add_attempt(session, run_id, agent_id, 1, {
            "canonical_charge_sheet": dict(CANONICAL_CHARGE_SHEET),
            "evidence_rules": EVIDENCE_RULES,
            "agent_profile_ref": agent_id,
            "prompt_version": "fake",
            "system_message": f"FAKE-JUDGE-SYSTEM {agent_id}",
            "user_message": json.dumps([a.validated_output for a in arguments]),
            "output_schema": {"properties": {"agent_id": {"enum": [agent_id]}}},
            "provider": "openrouter",
            "model_id": model_id,
            "advocate_inputs": [
                {"agent_id": a.agent_id, "execution_id": str(a.execution_id),
                 "attempt_number": a.attempt_number}
                for a in arguments
            ],
        })
        if agent_id == self.fail_for:
            self.failure(session, execution)
        return execution

    async def execute(self, session_factory, client, execution_id, *, on_terminal):
        def start():
            with session_factory() as session, session.begin():
                run_id = session.get_one(AgentExecution, execution_id).run_id
                session.execute(select(CaseRun.id).where(CaseRun.id == run_id).with_for_update())
                execution = session.get_one(AgentExecution, execution_id)
                assert execution.execution_status == "PENDING"
                execution.execution_status = "RUNNING"
                execution.started_at = datetime.now(timezone.utc)
                add_execution_event(session, execution, "EXECUTION_STARTED")
                return execution.input_snapshot, execution.model_id

        def finish(result):
            with session_factory() as session, session.begin():
                on_terminal(session, finish_attempt(session, execution_id, result))

        snapshot, model_id = await asyncio.to_thread(start)
        try:
            response = await client.complete_json(
                snapshot["system_message"], snapshot["user_message"], snapshot["output_schema"],
                model_id=model_id,
            )
            result = AttemptResult(
                "COMPLETED", raw_output=response.raw_output, validated_output=response.parsed
            )
        except ProviderError as exc:
            result = AttemptResult(exc.execution_status, exc.error_code, exc.safe_message)
        await asyncio.to_thread(finish, result)
        return AttemptOutcome(execution_id, result.execution_status, result.error_code)


@asynccontextmanager
async def orchestrating(factory, client, stage=None):
    orchestrator = Orchestrator(
        factory, client, judge_stage=stage or FakeJudgeStage(), model_id=MODEL
    )
    try:
        yield orchestrator
    finally:
        await orchestrator.shutdown()


def new_run(factory, **kw):
    kw.setdefault("idempotency_key", None)
    kw.setdefault("daily_limit", 100)
    return create_run(factory, normalise_charge_sheet({}), **kw).run_id


def execute_run(factory, client, stage=None):
    """Create a run and drive it until no background work is left."""
    run_id = new_run(factory)

    async def scenario():
        async with orchestrating(factory, client, stage) as orchestrator:
            await orchestrator.dispatch_run(run_id)
            await orchestrator.wait_idle()

    asyncio.run(scenario())
    return run_id


def run_status(factory, run_id):
    with factory() as session:
        return session.get_one(CaseRun, run_id).run_status


def latest(factory, run_id):
    with factory() as session:
        return latest_attempts(session, run_id)


def statuses(factory, run_id):
    return {k: (v.attempt_number, v.execution_status) for k, v in latest(factory, run_id).items()}


def events(factory, run_id):
    with factory() as session:
        return list(session.scalars(
            select(AuditEvent).where(AuditEvent.run_id == run_id).order_by(AuditEvent.id)))


def transitions(factory, run_id):
    return [(e.event_data["from"], e.event_data["to"])
            for e in events(factory, run_id) if e.event_type == "RUN_STATUS_CHANGED"]


def seed_run(factory, run_status, attempts):
    """Insert a run directly. ``attempts`` maps agent id to its attempts' statuses."""
    with factory.begin() as session:
        run = CaseRun(
            case_id="TRB-JS-001", run_status=run_status, request_hash="h",
            charge_sheet_snapshot={**CANONICAL_CHARGE_SHEET, "notes": None},
            completed_at=datetime.now(timezone.utc) if run_status == "COMPLETED" else None,
        )
        session.add(run)
        session.flush()
        for agent_id, states in attempts.items():
            for number, state in enumerate(states, 1):
                row = add_attempt(session, run.id, agent_id, number, {
                    "system_message": f"SECRET-SYSTEM {agent_id}", "user_message": "SECRET-USER",
                    "output_schema": {"properties": {"agent_id": {"enum": [agent_id]}}},
                    "provider": "openrouter", "model_id": "old/model", "prompt_version": "1.0.0",
                    "agent_profile_ref": agent_id,
                })
                row.execution_status = state
                if state not in ("PENDING", "RUNNING"):
                    row.completed_at = datetime.now(timezone.utc)
                if state == "COMPLETED":
                    row.validated_output = {"agent_id": agent_id}
                    row.raw_output = PRIVATE_RAW
                session.flush()
        return run.id


ALL_ADVOCATES = {a: ["COMPLETED"] for a in ADVOCATE_IDS}
ALL_JUDGES = {j: ["COMPLETED"] for j in JUDGE_IDS}
