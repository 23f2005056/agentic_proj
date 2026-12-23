"""The real judge stage: three isolated judges (AGENT_PROTOCOL.md §7-§10).

A judge's input is built only from the advocate arguments it is given, and is
executed only from its own stored snapshot. Nothing here reads another judge's
attempt or compares verdicts.
"""

from __future__ import annotations

import uuid
from collections.abc import Sequence

from sqlalchemy.orm import Session, sessionmaker

from app.agents.attempts import PROVIDER_NAME, add_attempt
from app.agents.executor import (
    AttemptOutcome,
    CompletionClient,
    TerminalHook,
    execute_attempt,
)
from app.agents.judge_profiles import JUDGE_PROFILES, get_judge
from app.agents.judge_prompts import build_judge_input_snapshot
from app.agents.judge_schemas import validate_judge_output
from app.db.models import AgentExecution
from app.orchestration.judge_stage import AdvocateArgument, JudgeSetupError


class TribunalJudgeStage:
    """Implements ``JudgeStage``. It holds no state, so judges share none."""

    def create_first_attempt(
        self,
        session: Session,
        run_id: uuid.UUID,
        agent_id: str,
        arguments: Sequence[AdvocateArgument],
        *,
        model_id: str,
    ) -> AgentExecution:
        judge = get_judge(agent_id)
        if judge.agent_id not in JUDGE_PROFILES:  # named as a setup failure in §8.2
            raise JudgeSetupError(
                f"The profile of {judge.agent_id} is not available.",
                category="PROFILE_UNAVAILABLE",
            )
        # Complete before anything is written: a package that cannot be built
        # leaves no row for this judge.
        snapshot = build_judge_input_snapshot(
            judge.agent_id, arguments, provider=PROVIDER_NAME, model_id=model_id
        )
        return add_attempt(session, run_id, judge.agent_id, 1, snapshot)

    async def execute(
        self,
        session_factory: sessionmaker[Session],
        client: CompletionClient,
        execution_id: uuid.UUID,
        *,
        on_terminal: TerminalHook,
    ) -> AttemptOutcome:
        return await execute_attempt(
            session_factory, client, execution_id,
            require_agent=get_judge, validate=validate_judge_output, on_terminal=on_terminal,
        )
