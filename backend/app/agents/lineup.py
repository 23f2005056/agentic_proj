"""Which model plays which agent, in each version of the Tribunal.

The course asks for two versions that differ in one thing only:

- Version 1: one LLM plays all seven agents (``TRIBUNAL_MODEL_ID``).
- Version 2: seven different LLMs, one for each agent.

The charge sheet, profiles, prompts, sequence and output formats are shared.
"""

from __future__ import annotations

from collections.abc import Mapping
from types import MappingProxyType

from app.agents.registry import ADVOCATE_IDS, JUDGE_IDS

VERSIONS = (1, 2)
_AGENT_IDS = ADVOCATE_IDS + JUDGE_IDS

# Seven makers, so that no two agents share a model family. All seven were listed by
# OpenRouter with structured outputs on 27 December 2026.
DEFAULT_VERSION_2_MODELS: Mapping[str, str] = MappingProxyType({
    "ADV-01": "qwen/qwen4-35b-a3b",
    "ADV-02": "mistralai/mistral-5-flash",
    "ADV-03": "deepseek/deepseek-v4.1-flash-1214",
    "ADV-04": "meta/muse-ember-1.1",
    "JUD-01": "google/gemini-helium",
    "JUD-02": "moonshotai/kimi-k3.2-flash",
    "JUD-03": "minimax/minimax-m4",
})


def _base(model_id: str) -> str:
    """``maker/model:free`` and ``~maker/model`` are the same LLM as ``maker/model``."""
    return model_id.strip().removeprefix("~").partition(":")[0].lower()


def complete_lineup(chosen: Mapping[str, str]) -> dict[str, str]:
    """The defaults with ``chosen`` on top. Raises ValueError unless it is seven LLMs."""
    if unknown := sorted(set(chosen) - set(_AGENT_IDS)):
        raise ValueError(f"unknown agent id: {', '.join(unknown)}")
    lineup = {**DEFAULT_VERSION_2_MODELS, **chosen}
    if not all(_base(model_id) for model_id in lineup.values()):
        raise ValueError("a model id must not be blank")
    if len({_base(model_id) for model_id in lineup.values()}) != len(_AGENT_IDS):
        raise ValueError("Version 2 needs seven different models, one for each agent")
    return {agent_id: lineup[agent_id].strip() for agent_id in _AGENT_IDS}


def model_for(
    version: int, agent_id: str, *, model_id: str, version_2_models: Mapping[str, str]
) -> str:
    return model_id if version == 1 else version_2_models[agent_id]
