"""Agent registry: stable identities and roles (API_CONTRACT.md §2.1).

This module holds identities only. Advocate instructions are in ``profiles`` and
judge instructions in ``judge_profiles``; judges are executed by
``app.orchestration.tribunal_judges``.
"""

from __future__ import annotations

from dataclasses import dataclass
from types import MappingProxyType


@dataclass(frozen=True)
class AdvocateDefinition:
    agent_id: str
    name: str
    role: str
    side: str
    profile_name: str


ADVOCATES = (
    AdvocateDefinition(
        "ADV-01", "Jon Snow", "defence_advocate", "defence", "The reluctant protector"
    ),
    AdvocateDefinition(
        "ADV-02", "Tyrion Lannister", "defence_advocate", "defence",
        "The strategist who weighs outcomes",
    ),
    AdvocateDefinition(
        "ADV-03", "Daenerys Targaryen", "prosecution_advocate", "prosecution",
        "The betrayed queen",
    ),
    AdvocateDefinition(
        "ADV-04", "Grey Worm", "prosecution_advocate", "prosecution",
        "The soldier who demands justice",
    ),
)


@dataclass(frozen=True)
class JudgeIdentity:
    agent_id: str
    name: str
    framework: str
    role: str = "judge"


JUDGES = (
    JudgeIdentity("JUD-01", "Judge A", "Duty and Right (Kant-inspired)"),
    JudgeIdentity("JUD-02", "Judge B", "Harm and Liberty (Mill-inspired)"),
    JudgeIdentity("JUD-03", "Judge C", "Power and Responsibility (Arendt-inspired)"),
)
ALL_AGENTS = ADVOCATES + JUDGES  # registry order
ADVOCATE_IDS = tuple(a.agent_id for a in ADVOCATES)
JUDGE_IDS = tuple(j.agent_id for j in JUDGES)
AGENT_ROLE = MappingProxyType({a.agent_id: a.role for a in ALL_AGENTS})

_BY_ID = MappingProxyType({a.agent_id: a for a in ADVOCATES})


class UnknownAdvocateError(ValueError):
    """The agent id is not one of the four advocates."""


def get_advocate(agent_id: str) -> AdvocateDefinition:
    try:
        return _BY_ID[agent_id]
    except KeyError:
        raise UnknownAdvocateError("Unknown advocate agent id.") from None
