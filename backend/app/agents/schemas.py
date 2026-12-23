"""Advocate output schema and structural validation (API_CONTRACT.md §12.1).

Validation is structural only. It does not show that a claim is true, that it is
within the evidence boundary, or that arguments are semantically distinct; those
need the human checklist in AGENT_PROTOCOL.md §15.
"""

from __future__ import annotations

from typing import Annotated, Any

from pydantic import (
    AfterValidator,
    BaseModel,
    ConfigDict,
    Field,
    ValidationError,
    ValidationInfo,
    field_validator,
)
from pydantic_core import PydanticCustomError

MAX_CLOSING_WORDS = 120


def count_words(text: str) -> int:
    return len(text.split())


def _non_empty(value: str) -> str:
    if not value.strip():
        raise PydanticCustomError("blank", "blank")
    return value  # preserved exactly as generated


NonEmptyStr = Annotated[str, AfterValidator(_non_empty)]


class AdvocateOutput(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, hide_input_in_errors=True)

    agent_id: str
    position: NonEmptyStr
    supporting_arguments: Annotated[list[NonEmptyStr], Field(min_length=3, max_length=3)]
    strongest_point_against: NonEmptyStr
    response_to_opposing_point: NonEmptyStr
    doubt: NonEmptyStr
    closing: NonEmptyStr

    @field_validator("agent_id")
    @classmethod
    def _matches_executing_agent(cls, value: str, info: ValidationInfo) -> str:
        if value != info.context["agent_id"]:
            raise PydanticCustomError("agent_mismatch", "agent_mismatch")
        return value

    @field_validator("supporting_arguments")
    @classmethod
    def _not_identical(cls, value: list[str]) -> list[str]:
        if len({item.strip().casefold() for item in value}) != len(value):
            raise PydanticCustomError("duplicate", "duplicate")
        return value

    @field_validator("closing")
    @classmethod
    def _word_limit(cls, value: str) -> str:
        if count_words(value) > MAX_CLOSING_WORDS:
            raise PydanticCustomError("too_many_words", "too_many_words")
        return value


# Fixed messages only: neither Pydantic's text nor model-generated text is used.
_ISSUES = {
    "missing": "Field is required.",
    "extra_forbidden": "Unexpected field.",
    "string_type": "Must be a string.",
    "list_type": "Must be a list.",
    "too_short": "Must contain exactly three items.",
    "too_long": "Must contain exactly three items.",
    "blank": "Must not be empty.",
    "agent_mismatch": "Does not match the executing agent.",
    "duplicate": "Items must not be identical.",
    "too_many_words": f"Must be at most {MAX_CLOSING_WORDS} words.",
}


class OutputValidationError(Exception):
    """The output failed validation. ``issues`` never contains generated text."""

    def __init__(self, issues: list[dict[str, str]]) -> None:
        super().__init__("The model output failed schema validation.")
        self.issues = issues


def _safe_issue(error: dict[str, Any]) -> dict[str, str]:
    loc = error["loc"]
    # The name of an unexpected field is chosen by the model, so it is not repeated.
    known = bool(loc) and loc[0] in AdvocateOutput.model_fields
    field = ".".join(str(part) for part in loc) if known else "output"
    return {"field": field, "issue": _ISSUES.get(error["type"], "Invalid value.")}


def validate_advocate_output(parsed: Any, agent_id: str) -> dict[str, Any]:
    """Return the validated output unchanged, or raise OutputValidationError."""
    issues: list[dict[str, str]] = []
    try:
        return AdvocateOutput.model_validate(parsed, context={"agent_id": agent_id}).model_dump()
    except ValidationError as exc:
        for error in exc.errors(include_input=False, include_context=False, include_url=False):
            issue = _safe_issue(error)
            if issue not in issues:
                issues.append(issue)
    # Raised outside the handler so the original error is not chained to it.
    raise OutputValidationError(issues)


def _without_titles(node: Any) -> Any:
    if isinstance(node, dict):
        return {
            key: _without_titles(value)
            for key, value in node.items()
            if not (key == "title" and isinstance(value, str))
        }
    return node


def advocate_output_schema(agent_id: str) -> dict[str, Any]:
    """JSON Schema sent to the provider for one advocate.

    PROVISIONAL: which keywords the endpoint accepts in strict mode (notably
    minItems/maxItems) is unknown until the ADR-007 live check. Local validation
    is the authoritative gate. The word limit cannot be expressed in JSON Schema.
    """
    schema = _without_titles(AdvocateOutput.model_json_schema())
    schema["properties"]["agent_id"] = {"type": "string", "enum": [agent_id]}
    return schema
