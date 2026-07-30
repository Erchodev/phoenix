import strawberry


@strawberry.type
class RatingBreakdownEntry:
    name: str
    score: float
    weight: float
    weight_share: float
    contribution: float


@strawberry.type
class ExampleRating:
    score: float
    band: str
    breakdown: list[RatingBreakdownEntry]


@strawberry.type
class ExperimentRating:
    score: float
    band: str
    n_examples_rated: int
    n_examples_total: int
