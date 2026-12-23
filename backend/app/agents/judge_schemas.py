"""Judge output schema and structural validation (API_CONTRACT.md §12.2).

Validation is structural only. It does not show that reasons are based on facts,
that the framework is applied faithfully, or that a judge does not claim to be the
philosopher; those need the human checklist in AGENT_PROTOCOL.md §15.
"""

from __future__ import annotations

from typing import Annotated, Any, Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationError, ValidationInfo, field_validator
from pydantic_core import PydanticCustomError

from app.agents.judge_profiles import get_judge
from app.agents.schemas import NonEmptyStr, OutputValidationError, _without_titles


class JudgeOutput(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, hide_input_in_errors=True)

    agent_id: str
    verdict: Literal["JUSTIFIED", "NOT JUSTIFIED"]
    main_principle: NonEmptyStr
    reasons: Annotated[list[NonEmptyStr], Field(min_length=2)]
    strongest_objection: NonEmptyStr
    response_to_objection: NonEmptyStr
    doubt: NonEmptyStr

    @field_validator("agent_id")
    @classmethod
    def _matches_executing_agent(cls, value: str, info: ValidationInfo) -> str:
        if value != info.context["agent_id"]:
            raise PydanticCustomError("agent_mismatch", "agent_mismatch")
        return value

    @field_validator("reasons")
    @classmethod
    def _distinct(cls, value: list[str]) -> list[str]:
        if len({item.strip().casefold() for item in value}) != len(value):
            raise PydanticCustomError("duplicate", "duplicate")
        return value


# Fixed messages only: neither Pydantic's text nor model-generated text is used.
_ISSUES = {
    "missing": "Field is required.",
    "extra_forbidden": "Unexpected field.",
    "string_type": "Must be a string.",
    "list_type": "Must be a list.",
    "literal_error": "Must be exactly JUSTIFIED or NOT JUSTIFIED.",
    "too_short": "Must contain at least two items.",
    "blank": "Must not be empty.",
    "agent_mismatch": "Does not match the executing agent.",
    "duplicate": "Items must not be identical.",
}


def _safe_issue(error: dict[str, Any]) -> dict[str, str]:
    loc = error["loc"]
    # The name of an unexpected field is chosen by the model, so it is not repeated.
    known = bool(loc) and loc[0] in JudgeOutput.model_fields
    field = ".".join(str(part) for part in loc) if known else "output"
    return {"field": field, "issue": _ISSUES.get(error["type"], "Invalid value.")}


def validate_judge_output(parsed: Any, agent_id: str) -> dict[str, Any]:
    """Return the validated output unchanged, or raise OutputValidationError."""
    get_judge(agent_id)
    issues: list[dict[str, str]] = []
    try:
        return JudgeOutput.model_validate(parsed, context={"agent_id": agent_id}).model_dump()
    except ValidationError as exc:
        for error in exc.errors(include_input=False, include_context=False, include_url=False):
            issue = _safe_issue(error)
            if issue not in issues:
                issues.append(issue)
    # Raised outside the handler so the original error is not chained to it.
    raise OutputValidationError(issues)


def judge_output_schema(agent_id: str) -> dict[str, Any]:
    """JSON Schema sent to the provider for one judge.

    PROVISIONAL until the ADR-007 live check, like the advocate schema. Local
    validation is the authoritative gate. JSON Schema does not express that
    reasons are distinct or that text is not blank.
    """
    schema = _without_titles(JudgeOutput.model_json_schema())
    schema["properties"]["agent_id"] = {"type": "string", "enum": [get_judge(agent_id).agent_id]}
    return schema
