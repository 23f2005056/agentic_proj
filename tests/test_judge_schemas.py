"""Judge output schema and strict local validation (API_CONTRACT.md §12.2)."""

import json

import pytest

from app.agents.judge_profiles import UnknownJudgeError
from app.agents.judge_schemas import judge_output_schema, validate_judge_output
from app.agents.registry import JUDGE_IDS
from app.agents.schemas import OutputValidationError

FIELDS = ["agent_id", "verdict", "main_principle", "reasons", "strongest_objection",
          "response_to_objection", "doubt"]


def output(**changes):
    return {
        "agent_id": "JUD-01", "verdict": "JUSTIFIED", "main_principle": "Principle.",
        "reasons": ["First.", "Second."], "strongest_objection": "Objection.",
        "response_to_objection": "Response.", "doubt": "Doubt.", **changes,
    }


def issues(value, agent_id="JUD-01"):
    with pytest.raises(OutputValidationError) as caught:
        validate_judge_output(value, agent_id)
    assert caught.value.__cause__ is None and caught.value.__context__ is None
    return caught.value.issues


@pytest.mark.parametrize("agent_id", JUDGE_IDS)
@pytest.mark.parametrize("verdict", ["JUSTIFIED", "NOT JUSTIFIED"])
def test_valid_output_is_returned_unchanged(agent_id, verdict):
    value = output(agent_id=agent_id, verdict=verdict, doubt="  Kept as written: é 龍  ")
    assert validate_judge_output(value, agent_id) == value


@pytest.mark.parametrize("verdict", [
    "justified", "Justified", " JUSTIFIED", "JUSTIFIED ", "JUSTIFIED.", "NOT_JUSTIFIED",
    "NOT  JUSTIFIED", "UNJUSTIFIED", "UNDECIDED", "", None, True, 1, ["JUSTIFIED"], {},
])
def test_any_other_verdict_is_rejected(verdict):
    assert issues(output(verdict=verdict)) == [
        {"field": "verdict", "issue": "Must be exactly JUSTIFIED or NOT JUSTIFIED."}]


@pytest.mark.parametrize("agent_id", ["JUD-02", "jud-01", "JUD-01 ", "ADV-01", "Kant", ""])
def test_the_agent_id_must_match_the_executing_judge(agent_id):
    assert issues(output(agent_id=agent_id)) == [
        {"field": "agent_id", "issue": "Does not match the executing agent."}]


@pytest.mark.parametrize("agent_id", ["ADV-01", "JUD-04", "jud-01", ""])
def test_only_a_judge_can_be_validated_or_given_a_schema(agent_id):
    with pytest.raises(UnknownJudgeError):
        validate_judge_output(output(agent_id=agent_id), agent_id)
    with pytest.raises(UnknownJudgeError):
        judge_output_schema(agent_id)


@pytest.mark.parametrize(("reasons", "field", "issue"), [
    ([], "reasons", "Must contain at least two items."),
    (["Only."], "reasons", "Must contain at least two items."),
    (["Same.", "Same."], "reasons", "Items must not be identical."),
    (["Same.", "  sAME. \n"], "reasons", "Items must not be identical."),
    (["Straße", "STRASSE"], "reasons", "Items must not be identical."),
    (["One.", "Two.", "one."], "reasons", "Items must not be identical."),
    (["One.", ""], "reasons.1", "Must not be empty."),
    (["One.", " \n\t"], "reasons.1", "Must not be empty."),
    (["One.", 2], "reasons.1", "Must be a string."),
    ("One. Two.", "reasons", "Must be a list."),
])
def test_reasons_must_be_at_least_two_distinct_texts(reasons, field, issue):
    assert issues(output(reasons=reasons)) == [{"field": field, "issue": issue}]


@pytest.mark.parametrize("count", [2, 3, 50])
def test_there_is_no_maximum_number_of_reasons(count):
    value = output(reasons=[f"Reason {i}." for i in range(count)])
    assert validate_judge_output(value, "JUD-01") == value


@pytest.mark.parametrize("field", FIELDS)
def test_every_field_is_required(field):
    value = output()
    del value[field]
    assert issues(value) == [{"field": field, "issue": "Field is required."}]


@pytest.mark.parametrize("field", [f for f in FIELDS if f not in ("agent_id", "verdict", "reasons")])
def test_text_fields_must_be_non_blank_strings(field):
    assert issues(output(**{field: " \n"})) == [{"field": field, "issue": "Must not be empty."}]
    assert issues(output(**{field: 5})) == [{"field": field, "issue": "Must be a string."}]


@pytest.mark.parametrize("extra", ["confidence", "final_verdict", "majority", "PRIVATE-NAME"])
def test_extra_fields_are_rejected_without_repeating_their_name(extra):
    found = issues(output(**{extra: "PRIVATE-TEXT"}))
    assert found == [{"field": "output", "issue": "Unexpected field."}]


def test_issues_never_repeat_generated_text():
    found = issues(output(verdict="PRIVATE-A", agent_id="PRIVATE-B", reasons=["PRIVATE-C"] * 2))
    assert len(found) == 3 and "PRIVATE" not in json.dumps(found)


@pytest.mark.parametrize("value", [None, [], "JUSTIFIED", 1])
def test_a_non_object_is_rejected(value):
    assert issues(value) == [{"field": "output", "issue": "Invalid value."}]


@pytest.mark.parametrize("agent_id", JUDGE_IDS)
def test_the_provider_schema(agent_id):
    text = {"type": "string"}
    assert judge_output_schema(agent_id) == {
        "type": "object",
        "additionalProperties": False,
        "required": FIELDS,
        "properties": {
            "agent_id": {"type": "string", "enum": [agent_id]},
            "verdict": {"type": "string", "enum": ["JUSTIFIED", "NOT JUSTIFIED"]},
            "main_principle": text,
            "reasons": {"type": "array", "items": text, "minItems": 2},
            "strongest_objection": text,
            "response_to_objection": text,
            "doubt": text,
        },
    }
