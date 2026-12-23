"""Advocate input construction, isolation and prompt versioning.

Allowed input: shared instructions, the canonical charge sheet, the common evidence
rules, the advocate's own profile and the output schema. The evidence rules mention
judges because they are common to all seven agents; that is not judge-specific."""

import hashlib
import json

import pytest

from app.agents.canonical import CANONICAL_CHARGE_SHEET, EVIDENCE_RULES, PROMPT_VERSION
from app.agents.profiles import ADVOCATE_PROFILES
from app.agents.prompts import (
    build_input_snapshot,
    compute_input_hash,
    render_system_message,
    render_user_message,
)
from app.agents.registry import ADVOCATES, UnknownAdvocateError

IDS = [a.agent_id for a in ADVOCATES]


def snapshot(agent_id="ADV-01"):
    return build_input_snapshot(agent_id, provider="openrouter", model_id="m/x")


def snapshot_hash(s):
    return compute_input_hash(s["system_message"], s["user_message"], s["output_schema"])


@pytest.mark.parametrize("agent", ADVOCATES, ids=lambda a: a.agent_id)
def test_system_message_contains_own_identity_profile_and_evidence_rules(agent):
    message = render_system_message(agent.agent_id)
    profile = ADVOCATE_PROFILES[agent.agent_id]
    assert agent.agent_id in message and agent.name in message and agent.profile_name in message
    for text in (profile.objective, profile.prohibition, *profile.must_consider,
                 *profile.must_acknowledge, EVIDENCE_RULES):
        assert text in message
    expected = "was justified" if agent.side == "defence" else "was not justified"
    assert f"You argue for the {agent.side}: that the killing {expected}." in message


@pytest.mark.parametrize("agent_id", IDS)
def test_no_other_agents_instructions_are_included(agent_id):
    s = snapshot(agent_id)
    text = s["system_message"] + s["user_message"]
    for other in ADVOCATES:
        if other.agent_id != agent_id:
            profile = ADVOCATE_PROFILES[other.agent_id]
            for marker in (other.agent_id, other.profile_name, profile.objective,
                           profile.prohibition):
                assert marker not in text
    for judge_marker in ("JUD-", "Judge A", "Judge B", "Judge C", "Kant", "Mill", "Arendt",
                         "Duty and Right", "Harm and Liberty", "Power and Responsibility",
                         "verdict"):
        assert judge_marker not in text
    # The only mention of judges is the common evidence rule.
    assert "judges" not in text.replace(EVIDENCE_RULES, "").lower()


def shared_instructions(agent):
    """The system message with the evidence rules and the agent's own parts removed."""
    profile = ADVOCATE_PROFILES[agent.agent_id]
    message = render_system_message(agent.agent_id)
    position = "was justified" if agent.side == "defence" else "was not justified"
    for part in (
        EVIDENCE_RULES,
        f'{agent.agent_id}, the advocate presenting the perspective of {agent.name} '
        f'("{agent.profile_name}")',
        f"{agent.side}: that the killing {position}.",
        profile.objective,
        "\n".join(f"- {item}" for item in profile.must_consider),
        "\n".join(f"- {item}" for item in profile.must_acknowledge),
        profile.prohibition,
        f'exactly "{agent.agent_id}"',
    ):
        assert message.count(part) == 1
        message = message.replace(part, "<>")
    return message


def test_only_the_agents_own_parts_differ_between_system_messages():
    assert len({shared_instructions(a) for a in ADVOCATES}) == 1


def test_output_schema_differs_only_in_the_agent_id():
    schemas = [snapshot(i)["output_schema"] for i in IDS]
    assert [s["properties"].pop("agent_id")["enum"] for s in schemas] == [[i] for i in IDS]
    assert all(s == schemas[0] for s in schemas)


def test_all_advocates_receive_the_same_charge_sheet_and_evidence_rules():
    snapshots = [snapshot(i) for i in IDS]
    for key in ("canonical_charge_sheet", "evidence_rules", "user_message", "prompt_version"):
        assert all(s[key] == snapshots[0][key] for s in snapshots)
    assert len({s["system_message"] for s in snapshots}) == 4


def test_charge_sheet_is_a_data_block_in_the_user_message_only():
    message = render_user_message()
    block = message.split("<charge_sheet>")[1].split("</charge_sheet>")[0]
    assert json.loads(block) == dict(CANONICAL_CHARGE_SHEET)
    for agent_id in IDS:
        for key in ("decision", "question", "evidence_boundary"):
            assert CANONICAL_CHARGE_SHEET[key] not in render_system_message(agent_id)


def test_snapshot_has_exactly_the_contract_fields_for_an_advocate():
    s = snapshot("ADV-03")
    assert set(s) == {
        "canonical_charge_sheet", "evidence_rules", "agent_profile_ref", "prompt_version",
        "system_message", "user_message", "output_schema", "provider", "model_id",
    }  # no advocate_inputs (judges only) and no notes
    assert set(s["canonical_charge_sheet"]) == set(CANONICAL_CHARGE_SHEET)
    assert s["agent_profile_ref"] == "ADV-03" and s["prompt_version"] == PROMPT_VERSION
    assert s["system_message"] == render_system_message("ADV-03")


def test_snapshots_are_deterministic_and_independent():
    first, second = snapshot(), snapshot()
    assert first == second
    first["canonical_charge_sheet"]["decision"] = "changed"
    first["output_schema"]["properties"].clear()
    assert snapshot() == second


def test_judges_cannot_be_rendered_as_advocates():
    with pytest.raises(UnknownAdvocateError):
        snapshot("JUD-01")


def test_input_hash_is_sorted_compact_utf8_sha256():
    schema = {"b": 1, "a": {"d": [2, 1], "c": "é"}}
    canonical = (
        '{"output_schema":{"a":{"c":"é","d":[2,1]},"b":1},'
        '"system_message":"S","user_message":"U"}'
    )
    expected = "sha256:" + hashlib.sha256(canonical.encode("utf-8")).hexdigest()
    assert compute_input_hash("S", "U", schema) == expected


def test_input_hash_ignores_key_order_but_not_content():
    # PostgreSQL JSONB does not keep key order, so this must hold after a reload.
    a = compute_input_hash("S", "U", {"x": 1, "y": {"p": 1, "q": 2}})
    assert a == compute_input_hash("S", "U", {"y": {"q": 2, "p": 1}, "x": 1})
    assert a != compute_input_hash("S ", "U", {"x": 1, "y": {"p": 1, "q": 2}})
    assert a != compute_input_hash("U", "S", {"x": 1, "y": {"p": 1, "q": 2}})
    assert len({snapshot_hash(snapshot(i)) for i in IDS}) == 4


# ------------------------------------------------------------------ prompt versioning
# Digests of the human-approved wording, one per released version. Append only: a
# wording change needs a new PROMPT_VERSION and a new entry; never edit an entry.
APPROVED_DIGESTS = {
    "1.0.0": "sha256:1de553076f9824ade29d35cbfe7584354fb44cdfe6f52121361159298b0d63a7",
}


def prompt_digest(system_messages, user_message):
    canonical = json.dumps(
        {"system_messages": system_messages, "user_message": user_message},
        sort_keys=True, separators=(",", ":"), ensure_ascii=False,
    )
    return "sha256:" + hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def rendered():
    return {i: render_system_message(i) for i in IDS}, render_user_message()


def test_rendered_prompts_match_the_approved_digest_for_this_version():
    assert PROMPT_VERSION in APPROVED_DIGESTS, "New prompt version: add its approved digest."
    assert prompt_digest(*rendered()) == APPROVED_DIGESTS[PROMPT_VERSION], (
        "Prompt wording changed: have it reviewed, bump PROMPT_VERSION and append a digest."
    )


def test_each_version_has_its_own_digest():
    assert len(set(APPROVED_DIGESTS.values())) == len(APPROVED_DIGESTS)


def test_digest_is_deterministic_and_covers_every_message():
    system, user = rendered()
    digest = prompt_digest(system, user)
    assert prompt_digest(dict(reversed(system.items())), user) == digest
    assert prompt_digest(system, user + " ") != digest
    for agent_id in IDS:
        assert prompt_digest({**system, agent_id: system[agent_id] + " "}, user) != digest
