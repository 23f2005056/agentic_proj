"""Advocate identities, profiles and canonical constants, checked against the specs."""

import re
from pathlib import Path

import pytest

from app.agents.canonical import CANONICAL_CHARGE_SHEET, EVIDENCE_RULES
from app.agents.profiles import ADVOCATE_PROFILES
from app.agents.registry import ADVOCATES, UnknownAdvocateError, get_advocate
from app.db.models import AGENT_IDS, AGENT_ROLES, CASE_ID

SPEC = Path(__file__).resolve().parents[1] / "specification"


def read(name):
    return (SPEC / name).read_text(encoding="utf-8")


def test_exactly_four_unique_advocates_matching_the_database_ids():
    ids = [a.agent_id for a in ADVOCATES]
    assert ids == [i for i in AGENT_IDS if i.startswith("ADV-")] == list(ADVOCATE_PROFILES)
    assert len({a.name for a in ADVOCATES}) == 4
    assert {a.role for a in ADVOCATES} == set(AGENT_ROLES) - {"judge"}


@pytest.mark.parametrize("agent", ADVOCATES, ids=lambda a: a.agent_id)
def test_identity_matches_the_api_contract_registry(agent):
    row = (
        f"| {agent.agent_id} | {agent.name} | {agent.role} | {agent.side} | {agent.profile_name} |"
    )
    assert row in read("API_CONTRACT.md")


@pytest.mark.parametrize("number, agent", list(enumerate(ADVOCATES, start=1)))
def test_profile_matches_project_spec_section_4(number, agent):
    section = re.search(rf"^## 4\.{number} .*?(?=^## )", read("PROJECT_SPEC.md"), re.S | re.M)[0]
    profile = ADVOCATE_PROFILES[agent.agent_id]
    considered, acknowledged = section.split("Must acknowledge:")
    assert profile.objective in considered
    assert re.findall(r"^- (.+)$", considered, re.M) == list(profile.must_consider)
    assert re.findall(r"^- (.+)$", acknowledged, re.M) == list(profile.must_acknowledge)
    assert profile.prohibition in acknowledged


def test_canonical_charge_sheet_matches_the_api_contract():
    assert set(CANONICAL_CHARGE_SHEET) == {
        "case_id", "defendant", "deceased", "decision", "question", "evidence_boundary",
    }
    contract = read("API_CONTRACT.md")
    for key, value in CANONICAL_CHARGE_SHEET.items():
        assert f"- {key}: `{value}`" in contract
    assert CANONICAL_CHARGE_SHEET["case_id"] == CASE_ID


def test_canonical_charge_sheet_is_immutable():
    with pytest.raises(TypeError):
        CANONICAL_CHARGE_SHEET["decision"] = "changed"


def test_evidence_rules_cover_the_documented_exclusions():
    for excluded in ("novel-only events", "actor and writer interviews", "Fan theories",
                     "Modern criminal law"):
        assert excluded in EVIDENCE_RULES


@pytest.mark.parametrize("agent_id", ["JUD-01", "ADV-05", "", "adv-01"])
def test_unknown_or_judge_ids_are_not_advocates(agent_id):
    with pytest.raises(UnknownAdvocateError):
        get_advocate(agent_id)
