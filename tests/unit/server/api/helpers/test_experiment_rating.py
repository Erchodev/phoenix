import pytest

from phoenix.server.api.helpers.experiment_rating import (
    classify_band,
    compute_example_rating,
    compute_experiment_rating,
)


class TestClassifyBand:
    @pytest.mark.parametrize(
        "score,expected",
        [
            (1.0, "ready"),
            (0.8, "ready"),
            (0.79, "needs_tweaking"),
            (0.5, "needs_tweaking"),
            (0.49, "needs_rework"),
            (0.0, "needs_rework"),
        ],
    )
    def test_boundaries(self, score: float, expected: str) -> None:
        assert classify_band(score) == expected


class TestComputeExampleRating:
    def test_weighted_mean_over_all_present_indicators(self) -> None:
        rating = compute_example_rating(
            scores={"groundedness": 1.0, "fluidity": 0.0},
            weights={"groundedness": 3.0, "fluidity": 1.0},
        )
        assert rating is not None
        assert rating.score == 0.75
        assert rating.band == "needs_tweaking"
        assert [b.name for b in rating.breakdown] == ["groundedness", "fluidity"]
        assert rating.breakdown[0].weight_share == 0.75
        assert rating.breakdown[0].contribution == 0.75
        assert rating.breakdown[1].weight_share == 0.25
        assert rating.breakdown[1].contribution == 0.0

    def test_renormalizes_over_present_indicators_only(self) -> None:
        # "correctness" is configured with a weight but has no score for this
        # example (e.g. no reference answer) -- it must not drag the score down.
        rating = compute_example_rating(
            scores={"groundedness": 1.0, "correctness": None},
            weights={"groundedness": 3.0, "correctness": 3.0},
        )
        assert rating is not None
        assert rating.score == 1.0
        assert rating.breakdown[0].weight_share == 1.0

    def test_ignores_indicators_with_zero_or_negative_weight(self) -> None:
        rating = compute_example_rating(
            scores={"groundedness": 1.0, "noise": 0.0},
            weights={"groundedness": 1.0, "noise": 0.0},
        )
        assert rating is not None
        assert [b.name for b in rating.breakdown] == ["groundedness"]

    def test_returns_none_when_no_configured_indicator_has_a_score(self) -> None:
        rating = compute_example_rating(
            scores={"other_metric": 1.0},
            weights={"groundedness": 1.0},
        )
        assert rating is None

    def test_returns_none_for_empty_weights(self) -> None:
        assert compute_example_rating(scores={"groundedness": 1.0}, weights={}) is None


class TestComputeExperimentRating:
    def test_mean_of_example_ratings(self) -> None:
        r1 = compute_example_rating({"g": 1.0}, {"g": 1.0})
        r2 = compute_example_rating({"g": 0.0}, {"g": 1.0})
        rating = compute_experiment_rating([r1, r2])
        assert rating is not None
        assert rating.score == 0.5
        assert rating.band == "needs_tweaking"
        assert rating.n_examples_rated == 2
        assert rating.n_examples_total == 2

    def test_excludes_none_ratings_from_mean_but_counts_them_as_total(self) -> None:
        r1 = compute_example_rating({"g": 1.0}, {"g": 1.0})
        r2 = compute_example_rating({}, {"g": 1.0})  # no score present -> None
        rating = compute_experiment_rating([r1, r2])
        assert rating is not None
        assert rating.score == 1.0
        assert rating.n_examples_rated == 1
        assert rating.n_examples_total == 2

    def test_returns_none_when_every_example_rating_is_none(self) -> None:
        assert compute_experiment_rating([None, None]) is None

    def test_returns_none_for_empty_input(self) -> None:
        assert compute_experiment_rating([]) is None
