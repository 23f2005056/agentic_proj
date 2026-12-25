"""Execute one agent attempt: one provider call, one terminal record.

Advocates and judges share this code and differ only in their validation rules.

Nothing here retries, chooses another model, starts other agents or changes the
run status. Database work happens in short units, each with its own session in a
worker thread; no session is open while the provider is called (ADR-012).
"""

from __future__ import annotations

import asyncio
import logging
import uuid
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any, Protocol

from sqlalchemy.orm import Session, sessionmaker

from app.agents.attempts import (
    AttemptResult,
    AttemptStateError,
    CallMetadata,
    finish_attempt,
    start_attempt,
)
from app.agents.registry import get_advocate
from app.agents.schemas import OutputValidationError, validate_advocate_output
from app.db.models import AgentExecution
from app.providers.errors import ProviderError
from app.providers.openrouter import ProviderResult

logger = logging.getLogger(__name__)

# Called inside the terminal transaction, after the attempt is updated and before
# commit, with the run row locked, so that orchestration can apply the settlement
# rule atomically (API_CONTRACT.md §8.2). It must only use the given session.
TerminalHook = Callable[[Session, AgentExecution], None]
# Returns the validated output, or raises OutputValidationError.
OutputValidator = Callable[[Any, str], dict[str, Any]]


class CompletionClient(Protocol):
    async def complete_json(
        self,
        system_message: str,
        user_message: str,
        json_schema: dict[str, Any],
        *,
        model_id: str | None = None,
    ) -> ProviderResult: ...


@dataclass(frozen=True)
class AttemptOutcome:
    """Status only; outputs are read from the database."""

    execution_id: uuid.UUID
    execution_status: str
    error_code: str | None


@dataclass(frozen=True)
class _Input:
    agent_id: str
    model_id: str
    system_message: str = field(repr=False)
    user_message: str = field(repr=False)
    output_schema: dict[str, Any] = field(repr=False)


# API_CONTRACT.md §8.3: an unexpected exception ends the attempt this way.
_INTERNAL_ERROR = AttemptResult(
    "FAILED", "INTERNAL_ERROR", "An internal error occurred during execution."
)


async def execute_advocate_attempt(
    session_factory: sessionmaker[Session],
    client: CompletionClient,
    execution_id: uuid.UUID,
    *,
    on_terminal: TerminalHook | None = None,
) -> AttemptOutcome:
    """Run a PENDING advocate attempt to a terminal status; see execute_attempt."""
    return await execute_attempt(
        session_factory, client, execution_id,
        require_agent=get_advocate, validate=validate_advocate_output, on_terminal=on_terminal,
    )


async def execute_attempt(
    session_factory: sessionmaker[Session],
    client: CompletionClient,
    execution_id: uuid.UUID,
    *,
    require_agent: Callable[[str], object],
    validate: OutputValidator,
    on_terminal: TerminalHook | None = None,
) -> AttemptOutcome:
    """Run a PENDING attempt of one role to a terminal status.

    ``require_agent`` raises if the attempt belongs to an agent of another role.
    Raises AttemptStateError, without calling the provider, if the attempt is not
    PENDING. If the surrounding task is cancelled during the provider call, the
    cancellation propagates and the attempt stays RUNNING for its owner (or
    startup reconciliation) to resolve.
    """
    attempt_input = await asyncio.to_thread(
        _start, session_factory, execution_id, require_agent
    )
    result = await _call_and_validate(client, attempt_input, validate)

    recorded = False
    try:
        await asyncio.to_thread(_finish, session_factory, execution_id, result, on_terminal)
        recorded = True
    except AttemptStateError:
        raise
    except Exception as exc:
        # For example output PostgreSQL cannot store. Only the type is logged.
        logger.error(
            "Recording attempt %s failed: %s", execution_id, type(exc).__name__
        )
    if not recorded:
        # The transaction rolled back, so the attempt is still RUNNING. This
        # repeats the database write only, never the provider call.
        result = _INTERNAL_ERROR
        await asyncio.to_thread(_finish, session_factory, execution_id, result, on_terminal)

    logger.info(
        "Attempt %s (%s) ended: status=%s error_code=%s",
        execution_id, attempt_input.agent_id, result.execution_status, result.error_code,
    )
    return AttemptOutcome(execution_id, result.execution_status, result.error_code)


def _start(
    session_factory: sessionmaker[Session],
    execution_id: uuid.UUID,
    require_agent: Callable[[str], object],
) -> _Input:
    with session_factory() as session, session.begin():
        execution = start_attempt(session, execution_id, require_agent=require_agent)
        # Read from the stored snapshot, not re-rendered: what is audited is what
        # is sent, and a retry replays the original input.
        snapshot = execution.input_snapshot
        return _Input(
            agent_id=execution.agent_id,
            model_id=execution.model_id,
            system_message=snapshot["system_message"],
            user_message=snapshot["user_message"],
            output_schema=snapshot["output_schema"],
        )


def _finish(
    session_factory: sessionmaker[Session],
    execution_id: uuid.UUID,
    result: AttemptResult,
    on_terminal: TerminalHook | None,
) -> None:
    with session_factory() as session, session.begin():
        execution = finish_attempt(session, execution_id, result)
        session.flush()
        if on_terminal is not None:
            on_terminal(session, execution)


async def _call_and_validate(
    client: CompletionClient, attempt_input: _Input, validate: OutputValidator
) -> AttemptResult:
    try:
        response = await client.complete_json(
            attempt_input.system_message,
            attempt_input.user_message,
            attempt_input.output_schema,
            model_id=attempt_input.model_id,
        )
        metadata = CallMetadata(
            served_model=response.model,
            served_provider=response.provider,
            input_tokens=response.input_tokens,
            output_tokens=response.output_tokens,
            total_tokens=response.total_tokens,
        )
        try:
            validated = validate(response.parsed, attempt_input.agent_id)
        except OutputValidationError as exc:
            return AttemptResult(
                "INVALID_OUTPUT",
                "SCHEMA_VALIDATION_FAILED",
                str(exc),
                raw_output=response.raw_output,
                issues=tuple(exc.issues),
                metadata=metadata,
            )
        return AttemptResult(
            "COMPLETED",
            raw_output=response.raw_output,
            validated_output=validated,
            metadata=metadata,
        )
    except ProviderError as exc:
        # The adapter's typed errors are the single source of the status and code.
        return AttemptResult(
            exc.execution_status,
            exc.error_code,
            exc.safe_message,
            raw_output=exc.raw_output,
            issues=({"field": "output", "issue": exc.safe_message},),
            metadata=CallMetadata(served_provider=exc.served_provider),
        )
    except Exception as exc:
        logger.error("Unexpected error during an attempt: %s", type(exc).__name__)
        return _INTERNAL_ERROR
