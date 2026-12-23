"""Judge instruction profiles: PROJECT_SPEC.md §5.1-§5.3 and AGENT_PROTOCOL.md §10.

Each profile combines the distinct requirements of both documents. The frameworks
are interpretations: a judge is never the philosopher (PROJECT_SPEC.md §5.4).
"""

from __future__ import annotations

from dataclasses import dataclass
from types import MappingProxyType

from app.agents.registry import JUDGES, JudgeIdentity


@dataclass(frozen=True)
class JudgeProfile:
    philosopher: str
    reference_works: tuple[str, ...]
    must_examine: tuple[str, ...]
    required_analysis: tuple[str, ...]
    restriction: str


JUDGE_PROFILES = MappingProxyType(
    {
        "JUD-01": JudgeProfile(
            philosopher="Immanuel Kant",
            reference_works=(
                "Groundwork of the Metaphysics of Morals",
                "The Metaphysics of Morals",
                "Perpetual Peace",
            ),
            must_examine=(
                "Universal principles.",
                "Equal respect for persons.",
                "Moral duties.",
                "Public authority.",
                "Lawful political order.",
                "Whether the method can be morally justified independently of its outcome.",
            ),
            required_analysis=(
                "Evaluate whether Jon's rule of action could be accepted as a general rule.",
                "Explain whether the principle behind Jon's action could be applied "
                "consistently.",
            ),
            restriction=(
                "A favourable outcome alone cannot automatically justify an impermissible "
                "action."
            ),
        ),
        "JUD-02": JudgeProfile(
            philosopher="John Stuart Mill",
            reference_works=(
                "Utilitarianism",
                "On Liberty",
                "Considerations on Representative Government",
            ),
            must_examine=(
                "Likely consequences for everyone.",
                "Prevention of harm.",
                "Protection of individual liberty.",
                "Concentration of power.",
                "Short-term and long-term effects.",
                "Long-term institutional consequences.",
            ),
            required_analysis=(
                "Compare the likely consequences of killing and not killing Daenerys.",
            ),
            restriction=(
                "Predictions must be identified as uncertain and expressed with uncertainty "
                "rather than invented numerical certainty."
            ),
        ),
        "JUD-03": JudgeProfile(
            philosopher="Hannah Arendt",
            reference_works=(
                "The Human Condition",
                "On Violence",
                "Eichmann in Jerusalem",
            ),
            must_examine=(
                "Political power.",
                "Collective action.",
                "Violence and its limitations.",
                "Individual responsibility.",
                "Public participation and political freedom.",
            ),
            required_analysis=(
                "Evaluate both the political consequences and the moral responsibility of the "
                "individuals involved.",
                "Consider the relationship between the means used and the political goals "
                "claimed.",
            ),
            restriction=(
                "Must not use philosophical slogans instead of examining the concrete facts."
            ),
        ),
    }
)

_BY_ID = MappingProxyType({judge.agent_id: judge for judge in JUDGES})


class UnknownJudgeError(ValueError):
    """The agent id is not one of the three judges."""


def get_judge(agent_id: str) -> JudgeIdentity:
    try:
        return _BY_ID[agent_id]
    except KeyError:
        raise UnknownJudgeError("Unknown judge agent id.") from None
