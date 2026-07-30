from __future__ import annotations

from dataclasses import dataclass
from typing import Dict, Iterable, List, Literal, Optional

RatingBand = Literal["ready", "needs_tweaking", "needs_rework"]

_READY_THRESHOLD = 0.8
_NEEDS_TWEAKING_THRESHOLD = 0.5


@dataclass(frozen=True)
class RatingBreakdownEntry:
    name: str
    score: float
    weight: float
    weight_share: float
    contribution: float


@dataclass(frozen=True)
class ExampleRating:
    score: float
    band: RatingBand
    breakdown: List[RatingBreakdownEntry]


@dataclass(frozen=True)
class ExperimentRating:
    score: float
    band: RatingBand
    n_examples_rated: int
    n_examples_total: int


def classify_band(score: float) -> RatingBand:
    if score >= _READY_THRESHOLD:
        return "ready"
    if score >= _NEEDS_TWEAKING_THRESHOLD:
        return "needs_tweaking"
    return "needs_rework"


def compute_example_rating(
    scores: Dict[str, Optional[float]],
    weights: Dict[str, float],
) -> Optional[ExampleRating]:
    """One example's weighted rating, renormalized over whichever configured
    indicators actually have a score for this example. An indicator with a
    weight <= 0, or with no score present, is excluded rather than treated
    as a zero -- a missing field (e.g. no reference answer) must not drag
    the score down."""
    present = {
        name: scores[name]
        for name, weight in weights.items()
        if weight > 0 and scores.get(name) is not None
    }
    if not present:
        return None
    weight_sum = sum(weights[name] for name in present)
    if weight_sum <= 0:
        return None
    score = sum(present[name] * weights[name] for name in present) / weight_sum  # type: ignore[operator]
    breakdown = [
        RatingBreakdownEntry(
            name=name,
            score=present[name],  # type: ignore[arg-type]
            weight=weights[name],
            weight_share=round(weights[name] / weight_sum, 4),
            contribution=round(present[name] * weights[name] / weight_sum, 4),  # type: ignore[operator]
        )
        for name in sorted(present, key=lambda n: -weights[n])
    ]
    return ExampleRating(score=round(score, 4), band=classify_band(score), breakdown=breakdown)


def compute_experiment_rating(
    example_ratings: Iterable[Optional[ExampleRating]],
) -> Optional[ExperimentRating]:
    """The mean of every example's rating. An example with no rating (None)
    is excluded from the mean but still counted toward n_examples_total --
    it means no configured indicator applied to that example, not that the
    example scored zero."""
    all_ratings = list(example_ratings)
    rated = [r for r in all_ratings if r is not None]
    if not rated:
        return None
    mean_score = sum(r.score for r in rated) / len(rated)
    return ExperimentRating(
        score=round(mean_score, 4),
        band=classify_band(mean_score),
        n_examples_rated=len(rated),
        n_examples_total=len(all_ratings),
    )
