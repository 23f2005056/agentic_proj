"""Structural validation of advocate output."""

import pytest

from app.agents.schemas import (
    AdvocateOutput,
    OutputValidationError,
    advocate_output_schema,
    count_words,
    validate_advocate_output,
)

SECRET = "GENERATED-PRIVATE-TEXT"


def output(**changes):
    value = {
        "agent_id": "ADV-01",
        "position": "The killing was justified. It was a last resort.",
        "supporting_arguments": ["First.", "Second.", "Third."],
        "strongest_point_against": "There was no trial.",
        "response_to_opposing_point": "No institution remained.",
        "doubt": "She might have changed.",
        "closing": "Consider the danger.",
    }
    value.update(changes)
    return value


def issues(value, agent_id="ADV-01"):
    with pytest.raises(OutputValidationError) as info:
        validate_advocate_output(value, agent_id)
    assert info.value.__cause__ is None and info.value.__context__ is None
    assert SECRET not in str(info.value) + repr(info.value) + repr(info.value.issues)
    return info.value.issues


def test_valid_output_is_returned_unchanged():
    value = output(doubt="  spacing is kept \n")
    assert validate_advocate_output(value, "ADV-01") == value


@pytest.mark.parametrize("name", list(AdvocateOutput.model_fields))
def test_every_field_is_required(name):
    value = output()
    del value[name]
    assert issues(value) == [{"field": name, "issue": "Field is required."}]


@pytest.mark.parametrize("name", [n for n in AdvocateOutput.model_fields
                                  if n not in ("agent_id", "supporting_arguments")])
@pytest.mark.parametrize("bad, issue", [
    ("", "Must not be empty."), (" \n\t", "Must not be empty."),
    (None, "Must be a string."), (5, "Must be a string."), ([SECRET], "Must be a string."),
])
def test_text_fields_must_be_non_empty_strings(name, bad, issue):
    assert issues(output(**{name: bad})) == [{"field": name, "issue": issue}]


@pytest.mark.parametrize("items", [[], ["a", "b"], ["a", "b", "c", "d"]])
def test_exactly_three_arguments(items):
    assert issues(output(supporting_arguments=items)) == [
        {"field": "supporting_arguments", "issue": "Must contain exactly three items."}
    ]


def test_arguments_must_be_a_list_of_non_empty_strings():
    assert issues(output(supporting_arguments=SECRET))[0]["issue"] == "Must be a list."
    assert issues(output(supporting_arguments=["a", " ", 3])) == [
        {"field": "supporting_arguments.1", "issue": "Must not be empty."},
        {"field": "supporting_arguments.2", "issue": "Must be a string."},
    ]


def test_arguments_identical_after_trimming_and_case_folding_are_rejected():
    assert issues(output(supporting_arguments=["Straße", "  STRASSE ", "c"])) == [
        {"field": "supporting_arguments", "issue": "Items must not be identical."}
    ]


def test_reworded_duplicates_are_not_detected():
    # Documents the limit: only textual identity is checked.
    value = output(supporting_arguments=["He had no choice.", "He had no choice!", "c"])
    assert validate_advocate_output(value, "ADV-01") == value


def test_closing_word_limit_boundary():
    assert count_words(" one\ttwo\n three  ") == 3
    assert validate_advocate_output(output(closing="w " * 120), "ADV-01")
    assert issues(output(closing="w " * 121)) == [
        {"field": "closing", "issue": "Must be at most 120 words."}
    ]


@pytest.mark.parametrize("claimed", ["ADV-02", "adv-01", " ADV-01", "", SECRET])
def test_agent_id_must_match_the_executing_agent(claimed):
    assert issues(output(agent_id=claimed)) == [
        {"field": "agent_id", "issue": "Does not match the executing agent."}
    ]


def test_unexpected_fields_are_rejected_without_repeating_their_names():
    assert issues({**output(), SECRET: SECRET, SECRET + "2": 1}) == [
        {"field": "output", "issue": "Unexpected field."}
    ]


def test_provider_schema_is_strict_and_matches_the_local_model():
    schema = advocate_output_schema("ADV-02")
    names = list(AdvocateOutput.model_fields)
    assert set(schema) == {"type", "properties", "required", "additionalProperties"}
    assert schema["type"] == "object" and schema["additionalProperties"] is False
    assert list(schema["properties"]) == schema["required"] == names
    assert schema["properties"]["agent_id"] == {"type": "string", "enum": ["ADV-02"]}
    assert schema["properties"]["supporting_arguments"] == {
        "type": "array", "items": {"type": "string"}, "minItems": 3, "maxItems": 3,
    }
