"""The boundary between orchestration and the judge agents.

Orchestration decides *when* judges run; a JudgeStage decides *how*. The real
implementation is ``app.orchestration.tribunal_judges.TribunalJudgeStage``. The
deployed application is deliberately given none, so it registers no route that
could start a run (see ``app.main.create_app``).
"""

from __future__ import annotations

import uuid
from collections.abc import Sequence
from dataclasses import dataclass, field
from typing import Any, Protocol

from sqlalchemy.orm import Session, sessionmaker

from app.agents.executor import AttemptOutcome, CompletionClient, TerminalHook
from app.db.models import AgentExecution


class JudgeSetupError(Exception):
    """A judge's input package cannot be built, for example because its profile
    cannot be loaded.

    A JudgeStage raises this, and nothing else, for such an expected failure. The
    run then settles as INCOMPLETE and the advocates' results are kept
    (API_CONTRACT.md §8.2). Any other exception, including every database error,
    is treated as a defect and propagates.

    ``category`` is a fixed label that is safe to log, never generated text.
    """

    def __init__(self, message: str, *, category: str = "UNSPECIFIED") -> None:
        super().__init__(message)
        self.category = category


@dataclass(frozen=True)
class AdvocateArgument:
    """One validated advocate argument, as supplied to a judge.

    Every judge gets its own copies, so judges share no mutable object
    (API_CONTRACT.md §13).
    """

    agent_id: str
    execution_id: uuid.UUID
    attempt_number: int
    validated_output: dict[str, Any] = field(repr=False)


class JudgeStage(Protocol):
    def create_first_attempt(
        self,
        session: Session,
        run_id: uuid.UUID,
        agent_id: str,
        arguments: Sequence[AdvocateArgument],
        *,
        model_id: str,
    ) -> AgentExecution:
        """Add the judge's PENDING attempt 1 with its complete input snapshot.

        Called only with all four advocate arguments, in registry order, inside
        the caller's transaction. It must not commit or roll back. Raises
        JudgeSetupError if the package cannot be built. Retries do not come here:
        they copy the stored snapshot.
        """

    async def execute(
        self,
        session_factory: sessionmaker[Session],
        client: CompletionClient,
        execution_id: uuid.UUID,
        *,
        on_terminal: TerminalHook,
    ) -> AttemptOutcome:
        """Run one PENDING judge attempt, with the same obligations as
        ``execute_advocate_attempt``: one provider call, no session open during
        it, and ``on_terminal`` called in the terminal transaction."""
