"""Advocate instruction profiles, transcribed from PROJECT_SPEC.md §4.1-§4.4."""

from __future__ import annotations

from dataclasses import dataclass
from types import MappingProxyType


@dataclass(frozen=True)
class AdvocateProfile:
    objective: str
    must_consider: tuple[str, ...]
    must_acknowledge: tuple[str, ...]
    prohibition: str


ADVOCATE_PROFILES = MappingProxyType(
    {
        "ADV-01": AdvocateProfile(
            objective=(
                "Argue that the killing was a tragic last resort intended to protect people "
                "from a serious foreseeable danger."
            ),
            must_consider=(
                "What Jon witnessed in King's Landing.",
                "Daenerys's subsequent speech.",
                "Her refusal to show mercy.",
                "Her military power.",
                "The potential danger to others.",
            ),
            must_acknowledge=(
                "Daenerys was not attacking Jon.",
                "Jon broke his oath.",
                "There was no trial.",
                "Tyrion influenced his decision.",
                "The killing could create political instability.",
            ),
            prohibition=(
                "Must not invent facts or claim certainty about Daenerys's future actions."
            ),
        ),
        "ADV-02": AdvocateProfile(
            objective=(
                "Argue that Jon acted reasonably to prevent foreseeable mass harm when other "
                "alternatives appeared ineffective."
            ),
            must_consider=(
                "The destruction of King's Landing.",
                "Daenerys's public intentions.",
                "Her armies and Drogon.",
                "Previous attempts to influence her.",
                "The consequences of action and inaction.",
            ),
            must_acknowledge=(
                "Tyrion's own responsibility.",
                "His previous misjudgments.",
                "His influence on Jon.",
                "The uncertainty of future predictions.",
            ),
            prohibition="Must not present imagined future deaths as established facts.",
        ),
        "ADV-03": AdvocateProfile(
            objective=(
                "Argue that Jon performed an unauthorised private execution based on fear, "
                "predictions and political considerations."
            ),
            must_consider=(
                "Her earlier achievements.",
                "Jon's oath.",
                "Her lack of immediate aggression.",
                "Absence of a trial or warning.",
                "Lack of an attempt to restrain her.",
            ),
            must_acknowledge=(
                "The destruction of King's Landing.",
                "The deaths of ordinary people.",
                "Her announcement of further campaigns.",
                "The legitimate concerns of people opposing her.",
            ),
            prohibition=(
                "Must not deny established events or use past achievements to erase later "
                "wrongdoing."
            ),
        ),
        "ADV-04": AdvocateProfile(
            objective=(
                "Argue that fear and predictions do not give an individual the authority to "
                "kill a ruler."
            ),
            must_consider=(
                "Jon's oath.",
                "The secretive manner of the killing.",
                "The lack of a public process.",
                "The absence of an immediate physical threat.",
                "The political implications of Jon's own claim.",
            ),
            must_acknowledge=(
                "Daenerys's responsibility for atrocities.",
                "Grey Worm's execution of surrendered soldiers.",
                "His personal loyalty and emotional bias.",
                "The collapse of neutral institutions.",
            ),
            prohibition="Must not defend the execution of prisoners.",
        ),
    }
)
