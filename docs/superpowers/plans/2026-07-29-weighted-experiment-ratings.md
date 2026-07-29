# Weighted Experiment Ratings Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Let a Phoenix dataset assign a numeric weight to each attached evaluator, and surface a weighted "rating" (0–1 score + ready/needs_tweaking/needs_rework band) per experiment run and per experiment, matching the concept in the internal `evalkit` tool's weighted rating but built on Phoenix's existing `DatasetEvaluators`/`Experiment`/`ExperimentRun` model.

**Architecture:** A nullable `weight` column on `DatasetEvaluators` (dataset-scoped evaluator alias = evalkit's "indicator name"). A pure Python module computes a weighted, renormalized rating from `{name: score}` + `{name: weight}` dicts — no I/O, directly portable from evalkit's own `weighted_rating.py`. Two new GraphQL data loaders read `ExperimentRunAnnotation` scores and `DatasetEvaluators` weights and feed them through that pure module to answer `ExperimentRun.rating` (per example) and `Experiment.rating` (mean across an experiment's runs). A single new mutation (`setDatasetEvaluatorWeight`) sets the weight, decoupled from the existing (complex, per-kind) evaluator create/update mutations. The frontend adds a weight-setting dialog, a "weight" column, and rating badges/breakdown in the experiments UI, styled with Phoenix's existing `Badge` component and design tokens.

**Tech Stack:** Python (SQLAlchemy async, Strawberry GraphQL, Alembic), TypeScript/React (Relay, react-aria-components, TanStack Table).

## Global Constraints

- Never add pre-release dependency versions to `pyproject.toml` (per CLAUDE.md) — not applicable here since this plan adds no new dependencies.
- Rating band thresholds are fixed: `score >= 0.8` → `"ready"`, `score >= 0.5` → `"needs_tweaking"`, else `"needs_rework"`. Not configurable in this plan (see spec's non-goals).
- `weight <= 0` or `weight == None` excludes an evaluator from the rating computation — same "opt-in, empty = off" convention the spec calls out.
- This repo directory is not a git repository — commit steps below are written as normal `git` commands per house style, but if `git` is unavailable in the execution environment, skip the commit step and note it; do not treat that as a task failure.

---

### Task 1: Add `weight` column to `DatasetEvaluators`

**Files:**
- Modify: `src/phoenix/db/models.py:3136-3175` (the `DatasetEvaluators` class)
- Create: a new Alembic migration under `src/phoenix/db/migrations/versions/`
- Test: `tests/unit/db/test_models.py` (create if it doesn't already cover simple column presence; otherwise add to the nearest existing model test file — see step 1)

**Interfaces:**
- Produces: `models.DatasetEvaluators.weight: Optional[float]` — nullable column, `None` by default, read/written directly as a plain Python float/None.

- [ ] **Step 1: Confirm there's no existing test scaffolding to extend, then write a failing test for the column**

Run `grep -rn "class TestDatasetEvaluators\|def test.*dataset_evaluator" tests/unit/db/ 2>/dev/null` to check for an existing home. If nothing relevant turns up, create `tests/unit/db/test_dataset_evaluators_weight.py`:

```python
from typing import Optional

import pytest
from sqlalchemy import select

from phoenix.db import models
from phoenix.db.types.evaluators import InputMapping
from phoenix.db.types.identifier import Identifier
from phoenix.server.types import DbSessionFactory


async def test_dataset_evaluator_weight_defaults_to_none_and_is_settable(
    db: DbSessionFactory,
) -> None:
    async with db() as session:
        dataset = models.Dataset(name="rating-weight-test-dataset", metadata_={})
        session.add(dataset)
        await session.flush()

        evaluator = models.BuiltinEvaluator(
            kind="BUILTIN",
            key="rating-weight-test-key",
            input_schema={},
            output_configs=[],
        )
        session.add(evaluator)
        await session.flush()

        dataset_evaluator = models.DatasetEvaluators(
            dataset_id=dataset.id,
            evaluator_id=evaluator.id,
            name=Identifier(root="groundedness"),
            input_mapping=InputMapping(literal_mapping={}, path_mapping={}),
            project=models.Project(name="rating-weight-test-project"),
        )
        session.add(dataset_evaluator)
        await session.flush()
        dataset_evaluator_id = dataset_evaluator.id

    async with db() as session:
        loaded = await session.get(models.DatasetEvaluators, dataset_evaluator_id)
        assert loaded is not None
        assert loaded.weight is None

        loaded.weight = 2.5

    async with db() as session:
        reloaded: Optional[models.DatasetEvaluators] = await session.get(
            models.DatasetEvaluators, dataset_evaluator_id
        )
        assert reloaded is not None
        assert reloaded.weight == 2.5
```

- [ ] **Step 2: Run the test to verify it fails**

Run: `uv run pytest tests/unit/db/test_dataset_evaluators_weight.py -v`
Expected: FAIL with `AttributeError: 'DatasetEvaluators' object has no attribute 'weight'` (or a SQLAlchemy mapping error), since the column doesn't exist yet.

- [ ] **Step 3: Add the column to the model**

In `src/phoenix/db/models.py`, inside `class DatasetEvaluators(HasId):` (starting at line 3136), add the `weight` field right after `description` (line 3147):

```python
    description: Mapped[Optional[str]] = mapped_column(String, nullable=True)
    weight: Mapped[Optional[float]] = mapped_column(nullable=True)
```

This follows the same bare-`Mapped[Optional[float]]` convention already used for `SpanAnnotation.score` (`src/phoenix/db/models.py:1172`).

- [ ] **Step 4: Generate and fill in the Alembic migration**

Run: `uv run --directory src/phoenix/db alembic -c alembic.ini revision -m "add weight to dataset_evaluators"`

(`--directory` runs the command with that directory as cwd, which matters because Alembic resolves its `alembic.ini`'s relative `script_location = migrations` against the current working directory, not the ini file's own location — running from repo root with just `-c src/phoenix/db/alembic.ini` would look for migrations in the wrong place.)

This creates a new file in `src/phoenix/db/migrations/versions/` with an auto-generated revision id and `down_revision` set to the current head (`c9d0e1f2a3b4` — verify this is still the head by running `uv run --directory src/phoenix/db alembic -c alembic.ini heads` first; if a newer head exists, Alembic fills in the correct value automatically since it reads the versions directory itself). Edit the generated file's body to:

```python
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op


def upgrade() -> None:
    with op.batch_alter_table("dataset_evaluators") as batch_op:
        batch_op.add_column(
            sa.Column("weight", sa.Float(), nullable=True),
        )


def downgrade() -> None:
    with op.batch_alter_table("dataset_evaluators") as batch_op:
        batch_op.drop_column("weight")
```

(Keep the auto-generated `revision`/`down_revision`/`branch_labels`/`depends_on` assignments and docstring header as generated — only replace `upgrade`/`downgrade` and add the `sa`/`op` imports shown above if not already present.)

- [ ] **Step 5: Run the test to verify it passes**

Run: `uv run pytest tests/unit/db/test_dataset_evaluators_weight.py -v`
Expected: PASS. (The test DB is created fresh from `models.py`'s metadata in tests, not by replaying migrations, so the model change alone makes this pass — the migration is what makes the change apply to a real persistent database on upgrade.)

- [ ] **Step 6: Commit**

```bash
git add src/phoenix/db/models.py src/phoenix/db/migrations/versions/*_add_weight_to_dataset_evaluators.py tests/unit/db/test_dataset_evaluators_weight.py
git commit -m "feat(db): add nullable weight column to dataset_evaluators"
```

---

### Task 2: Pure weighted-rating computation module

**Files:**
- Create: `src/phoenix/server/api/helpers/experiment_rating.py`
- Test: `tests/unit/server/api/helpers/test_experiment_rating.py`

**Interfaces:**
- Produces:
  - `RatingBand = Literal["ready", "needs_tweaking", "needs_rework"]`
  - `@dataclass(frozen=True) class RatingBreakdownEntry: name: str; score: float; weight: float; weight_share: float; contribution: float`
  - `@dataclass(frozen=True) class ExampleRating: score: float; band: RatingBand; breakdown: list[RatingBreakdownEntry]`
  - `@dataclass(frozen=True) class ExperimentRating: score: float; band: RatingBand; n_examples_rated: int; n_examples_total: int`
  - `classify_band(score: float) -> RatingBand`
  - `compute_example_rating(scores: dict[str, Optional[float]], weights: dict[str, float]) -> Optional[ExampleRating]`
  - `compute_experiment_rating(example_ratings: Iterable[Optional[ExampleRating]]) -> Optional[ExperimentRating]`
- Consumed by: Task 5 (`ExperimentRun.rating`) and Task 6 (`Experiment.rating`).

- [ ] **Step 1: Write the failing tests**

Create `tests/unit/server/api/helpers/test_experiment_rating.py`:

```python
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
        assert rating.band == "ready"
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
        assert rating.band == "needs_rework"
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
```

- [ ] **Step 2: Run the tests to verify they fail**

Run: `uv run pytest tests/unit/server/api/helpers/test_experiment_rating.py -v`
Expected: FAIL with `ModuleNotFoundError: No module named 'phoenix.server.api.helpers.experiment_rating'`.

- [ ] **Step 3: Implement the module**

Create `src/phoenix/server/api/helpers/experiment_rating.py`:

```python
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
```

- [ ] **Step 4: Run the tests to verify they pass**

Run: `uv run pytest tests/unit/server/api/helpers/test_experiment_rating.py -v`
Expected: PASS (14 tests).

- [ ] **Step 5: Commit**

```bash
git add src/phoenix/server/api/helpers/experiment_rating.py tests/unit/server/api/helpers/test_experiment_rating.py
git commit -m "feat(evals): add pure weighted-rating computation module"
```

---

### Task 3: GraphQL rating types + `DatasetEvaluator.weight` field

**Files:**
- Create: `src/phoenix/server/api/types/ExperimentRating.py`
- Modify: `src/phoenix/server/api/types/Evaluator.py` (add `weight` field to `DatasetEvaluator`, around line 917)
- Test: `tests/unit/server/api/types/test_Evaluator.py` (create if no such file exists — check first)

**Interfaces:**
- Consumes: nothing new (reads `models.DatasetEvaluators.weight` from Task 1 via the existing `_get_record` helper on `DatasetEvaluator`, `Evaluator.py:1072`).
- Produces:
  - `strawberry.type RatingBreakdownEntry { name: str; score: float; weight: float; weight_share: float; contribution: float }`
  - `strawberry.type ExampleRating { score: float; band: str; breakdown: list[RatingBreakdownEntry] }`
  - `strawberry.type ExperimentRating { score: float; band: str; n_examples_rated: int; n_examples_total: int }`
  - `DatasetEvaluator.weight: Optional[float]` GraphQL field.

- [ ] **Step 1: Check for an existing test file, then write the failing test**

Run `ls tests/unit/server/api/types/test_Evaluator.py 2>/dev/null` to see if it exists. If it does, add the class below to it; otherwise create it with:

```python
from strawberry.relay import GlobalID

from phoenix.db import models
from phoenix.server.types import DbSessionFactory
from tests.unit.graphql import AsyncGraphQLClient


class TestDatasetEvaluatorWeight:
    async def test_weight_defaults_to_null_and_reflects_stored_value(
        self,
        db: DbSessionFactory,
        gql_client: AsyncGraphQLClient,
    ) -> None:
        async with db() as session:
            dataset = models.Dataset(name="weight-field-test-dataset", metadata_={})
            session.add(dataset)
            await session.flush()
            evaluator = models.BuiltinEvaluator(
                kind="BUILTIN", key="weight-field-test-key", input_schema={}, output_configs=[]
            )
            session.add(evaluator)
            await session.flush()
            from phoenix.db.types.evaluators import InputMapping
            from phoenix.db.types.identifier import Identifier

            dataset_evaluator = models.DatasetEvaluators(
                dataset_id=dataset.id,
                evaluator_id=evaluator.id,
                name=Identifier(root="groundedness"),
                input_mapping=InputMapping(literal_mapping={}, path_mapping={}),
                project=models.Project(name="weight-field-test-project"),
            )
            session.add(dataset_evaluator)
            await session.flush()
            dataset_evaluator_id = dataset_evaluator.id

        query = """
          query ($id: ID!) {
            node(id: $id) {
              ... on DatasetEvaluator { weight }
            }
          }
        """
        gid = str(GlobalID(type_name="DatasetEvaluator", node_id=str(dataset_evaluator_id)))
        response = await gql_client.execute(query, {"id": gid})
        assert not response.errors
        assert response.data == {"node": {"weight": None}}

        async with db() as session:
            record = await session.get(models.DatasetEvaluators, dataset_evaluator_id)
            assert record is not None
            record.weight = 3.5

        response = await gql_client.execute(query, {"id": gid})
        assert not response.errors
        assert response.data == {"node": {"weight": 3.5}}
```

- [ ] **Step 2: Run the test to verify it fails**

Run: `uv run pytest tests/unit/server/api/types/test_Evaluator.py -v -k weight`
Expected: FAIL — GraphQL error `Cannot query field "weight" on type "DatasetEvaluator"`.

- [ ] **Step 3: Create the rating types module**

Create `src/phoenix/server/api/types/ExperimentRating.py`:

```python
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
```

- [ ] **Step 4: Add the `weight` field to `DatasetEvaluator`**

In `src/phoenix/server/api/types/Evaluator.py`, add this field right after the `name` field (after line 915, before `updated_at` at line 917):

```python
    @strawberry.field
    async def weight(
        self,
        info: Info[Context, None],
    ) -> Optional[float]:
        record = await self._get_record(info)
        return record.weight
```

- [ ] **Step 5: Run the test to verify it passes**

Run: `uv run pytest tests/unit/server/api/types/test_Evaluator.py -v -k weight`
Expected: PASS.

- [ ] **Step 6: Regenerate the GraphQL schema snapshot**

Run: `grep -rn "schema.graphql\|print_schema\|export_schema" Makefile | head -5` to find the schema-export target (Phoenix keeps a checked-in `.graphql` schema file used by the frontend codegen). Run whatever target that reveals (commonly `make schema` or `uv run python -m phoenix.server.api.schema`) to regenerate it, then `git diff` the schema file to confirm it now includes `weight` on `DatasetEvaluator` and the three new types.

- [ ] **Step 7: Commit**

```bash
git add src/phoenix/server/api/types/ExperimentRating.py src/phoenix/server/api/types/Evaluator.py tests/unit/server/api/types/test_Evaluator.py app/schema.graphql
git commit -m "feat(api): add ExperimentRating GraphQL types and DatasetEvaluator.weight field"
```

(Adjust the schema file path in the `git add` to whatever Step 6 revealed if it isn't `app/schema.graphql`.)

---

### Task 4: `setDatasetEvaluatorWeight` mutation

**Files:**
- Modify: `src/phoenix/server/api/mutations/evaluator_mutations.py`
- Test: `tests/unit/server/api/mutations/test_evaluator_mutations.py`

**Interfaces:**
- Consumes: `models.DatasetEvaluators.weight` (Task 1).
- Produces: GraphQL mutation `setDatasetEvaluatorWeight(input: SetDatasetEvaluatorWeightInput!) -> SetDatasetEvaluatorWeightPayload { evaluator: DatasetEvaluator!, query: Query! }`, input `{ datasetEvaluatorId: ID!, weight: Float }`.

- [ ] **Step 1: Write the failing test**

Add to `tests/unit/server/api/mutations/test_evaluator_mutations.py` (new class, can go at the end of the file):

```python
class TestSetDatasetEvaluatorWeight:
    _MUTATION = """
      mutation($input: SetDatasetEvaluatorWeightInput!) {
        setDatasetEvaluatorWeight(input: $input) {
          evaluator { id weight }
          query { __typename }
        }
      }
    """

    async def test_sets_and_clears_weight(
        self,
        db: DbSessionFactory,
        gql_client: AsyncGraphQLClient,
        empty_dataset: models.Dataset,
        assign_exact_match_builtin_evaluator_to_dataset: Any,
    ) -> None:
        dataset_evaluator = await assign_exact_match_builtin_evaluator_to_dataset(empty_dataset.id)
        gid = str(GlobalID(type_name="DatasetEvaluator", node_id=str(dataset_evaluator.id)))

        result = await gql_client.execute(
            self._MUTATION, {"input": {"datasetEvaluatorId": gid, "weight": 2.0}}
        )
        assert result.data and not result.errors
        assert result.data["setDatasetEvaluatorWeight"]["evaluator"]["weight"] == 2.0

        result = await gql_client.execute(
            self._MUTATION, {"input": {"datasetEvaluatorId": gid, "weight": None}}
        )
        assert result.data and not result.errors
        assert result.data["setDatasetEvaluatorWeight"]["evaluator"]["weight"] is None

    async def test_rejects_non_positive_weight(
        self,
        db: DbSessionFactory,
        gql_client: AsyncGraphQLClient,
        empty_dataset: models.Dataset,
        assign_exact_match_builtin_evaluator_to_dataset: Any,
    ) -> None:
        dataset_evaluator = await assign_exact_match_builtin_evaluator_to_dataset(empty_dataset.id)
        gid = str(GlobalID(type_name="DatasetEvaluator", node_id=str(dataset_evaluator.id)))

        result = await gql_client.execute(
            self._MUTATION, {"input": {"datasetEvaluatorId": gid, "weight": 0}}
        )
        assert result.errors
        assert "positive" in result.errors[0].message

    async def test_not_found_raises(
        self,
        gql_client: AsyncGraphQLClient,
    ) -> None:
        gid = str(GlobalID(type_name="DatasetEvaluator", node_id="999999"))
        result = await gql_client.execute(
            self._MUTATION, {"input": {"datasetEvaluatorId": gid, "weight": 1.0}}
        )
        assert result.errors
```

This test class needs `assign_exact_match_builtin_evaluator_to_dataset` in scope — it's already a fixture in `tests/unit/server/api/conftest.py`, auto-discovered by pytest for any test under `tests/unit/server/api/`, so no import is needed.

- [ ] **Step 2: Run the tests to verify they fail**

Run: `uv run pytest tests/unit/server/api/mutations/test_evaluator_mutations.py -v -k SetDatasetEvaluatorWeight`
Expected: FAIL — GraphQL error `Cannot query field "setDatasetEvaluatorWeight" on type "Mutation"` (or similar "Unknown type SetDatasetEvaluatorWeightInput").

- [ ] **Step 3: Add the input/payload types and mutation**

In `src/phoenix/server/api/mutations/evaluator_mutations.py`, add these types right after `DatasetEvaluatorMutationPayload` (after line 343):

```python
@strawberry.input
class SetDatasetEvaluatorWeightInput:
    dataset_evaluator_id: GlobalID
    weight: Optional[float] = None


@strawberry.type
class SetDatasetEvaluatorWeightPayload:
    evaluator: DatasetEvaluator
    query: Query
```

Then add this method to `EvaluatorMutationMixin` (right after the class opens, before `create_dataset_llm_evaluator` at line 455 — order within the mixin doesn't matter functionally, but keeping weight-related mutations together at the top makes the file easier to navigate):

```python
    @strawberry.mutation(permission_classes=[IsNotReadOnly, IsNotViewer, IsLocked])  # type: ignore
    async def set_dataset_evaluator_weight(
        self, info: Info[Context, None], input: SetDatasetEvaluatorWeightInput
    ) -> SetDatasetEvaluatorWeightPayload:
        if input.weight is not None and input.weight <= 0:
            raise BadRequest("weight must be a positive number")
        dataset_evaluator_rowid = from_global_id_with_expected_type(
            global_id=input.dataset_evaluator_id,
            expected_type_name=DatasetEvaluator.__name__,
        )
        async with info.context.db() as session:
            dataset_evaluator = await session.get(models.DatasetEvaluators, dataset_evaluator_rowid)
            if dataset_evaluator is None:
                raise NotFound(
                    f"DatasetEvaluator with id {input.dataset_evaluator_id} not found"
                )
            dataset_evaluator.weight = input.weight
        return SetDatasetEvaluatorWeightPayload(
            evaluator=DatasetEvaluator(id=dataset_evaluator_rowid),
            query=Query(),
        )
```

- [ ] **Step 4: Run the tests to verify they pass**

Run: `uv run pytest tests/unit/server/api/mutations/test_evaluator_mutations.py -v -k SetDatasetEvaluatorWeight`
Expected: PASS (3 tests).

- [ ] **Step 5: Regenerate the GraphQL schema snapshot**

Same command found in Task 3 Step 6. Confirm the diff adds `setDatasetEvaluatorWeight` to `Mutation` and the two new input/payload types.

- [ ] **Step 6: Commit**

```bash
git add src/phoenix/server/api/mutations/evaluator_mutations.py tests/unit/server/api/mutations/test_evaluator_mutations.py app/schema.graphql
git commit -m "feat(api): add setDatasetEvaluatorWeight mutation"
```

---

### Task 5: `ExperimentRun.rating` (per-example rating)

**Files:**
- Create: `src/phoenix/server/api/dataloaders/experiment_run_ratings.py`
- Modify: `src/phoenix/server/api/dataloaders/__init__.py`
- Modify: `src/phoenix/server/api/types/ExperimentRun.py`
- Test: `tests/unit/server/api/types/test_Experiment.py` (new fixture + test class)

**Interfaces:**
- Consumes: `compute_example_rating` (Task 2), `ExampleRating`/`RatingBreakdownEntry` GraphQL types (Task 3), `models.DatasetEvaluators.weight` (Task 1).
- Produces: `ExperimentRunRatingsDataLoader` (batches by `experiment_run_id: int`, returns `Optional[ExampleRating]`), registered on `context.data_loaders.experiment_run_ratings`. `ExperimentRun.rating: Optional[ExampleRating]` GraphQL field.
- Consumed by: Task 9 (frontend `ExperimentCompareTable.tsx`, which already queries fields on this same `run` type via `repeatedRunGroup.runs`).

- [ ] **Step 1: Add an optional `weight` param to the test fixture factory**

In `tests/unit/server/api/conftest.py`, modify `_assign_exact_match_builtin_evaluator_to_dataset` (around line 1031-1082) to accept and pass through weight:

```python
    async def _assign_exact_match_builtin_evaluator_to_dataset(
        dataset_id: int,
        *,
        name: Optional[Identifier] = None,
        input_mapping: Optional[InputMapping] = None,
        output_configs: Optional[list[OutputConfigType]] = None,
        weight: Optional[float] = None,
    ) -> models.DatasetEvaluators:
```

And in the `models.DatasetEvaluators(...)` construction inside it, add `weight=weight,` as a new keyword argument alongside `output_configs=resolved_output_configs,`. This is backward compatible: every existing caller that omits `weight` keeps getting `weight=None`, unchanged behavior.

- [ ] **Step 2: Write the failing test**

Add to `tests/unit/server/api/types/test_Experiment.py`:

```python
@pytest.fixture
async def experiment_with_weighted_evaluators(
    db: DbSessionFactory,
    assign_exact_match_builtin_evaluator_to_dataset: Any,
) -> dict[str, int]:
    """
    One dataset, two examples, one experiment, one run per example.
    Two dataset evaluators are configured with weights ("groundedness"=3,
    "fluidity"=1); annotations matching those names are recorded on the runs.

    Run for example 1: groundedness=1.0, fluidity=0.0 -> weighted rating 0.75
    Run for example 2: groundedness=0.0, no fluidity score -> renormalized rating 0.0
    """
    async with db() as session:
        dataset = models.Dataset(name="weighted-rating-dataset", metadata_={})
        session.add(dataset)
        await session.flush()

        examples = [
            models.DatasetExample(
                dataset_id=dataset.id,
                created_at=datetime(2020, 1, 1, tzinfo=timezone.utc),
            )
            for _ in range(2)
        ]
        session.add_all(examples)
        await session.flush()

        version = models.DatasetVersion(dataset_id=dataset.id, metadata_={})
        session.add(version)
        await session.flush()

        session.add_all(
            models.DatasetExampleRevision(
                dataset_example_id=example.id,
                dataset_version_id=version.id,
                input={"input": "input"},
                output={"output": "output"},
                metadata_={},
                revision_kind="CREATE",
            )
            for example in examples
        )

        experiment = models.Experiment(
            dataset_id=dataset.id,
            dataset_version_id=version.id,
            name="weighted-rating-experiment",
            repetitions=1,
            metadata_={},
        )
        session.add(experiment)
        await session.flush()

        runs = [
            models.ExperimentRun(
                experiment_id=experiment.id,
                dataset_example_id=example.id,
                output={"output-key": "output-value"},
                repetition_number=1,
                start_time=datetime(2020, 1, 1, tzinfo=timezone.utc),
                end_time=datetime(2020, 1, 1, tzinfo=timezone.utc),
            )
            for example in examples
        ]
        session.add_all(runs)
        await session.flush()

        session.add_all(
            [
                models.ExperimentRunAnnotation(
                    experiment_run_id=runs[0].id,
                    name="groundedness",
                    annotator_kind="CODE",
                    score=1.0,
                    metadata_={},
                    start_time=datetime(2020, 1, 1, tzinfo=timezone.utc),
                    end_time=datetime(2020, 1, 1, tzinfo=timezone.utc),
                ),
                models.ExperimentRunAnnotation(
                    experiment_run_id=runs[0].id,
                    name="fluidity",
                    annotator_kind="CODE",
                    score=0.0,
                    metadata_={},
                    start_time=datetime(2020, 1, 1, tzinfo=timezone.utc),
                    end_time=datetime(2020, 1, 1, tzinfo=timezone.utc),
                ),
                models.ExperimentRunAnnotation(
                    experiment_run_id=runs[1].id,
                    name="groundedness",
                    annotator_kind="CODE",
                    score=0.0,
                    metadata_={},
                    start_time=datetime(2020, 1, 1, tzinfo=timezone.utc),
                    end_time=datetime(2020, 1, 1, tzinfo=timezone.utc),
                ),
            ]
        )
        await session.flush()

        # Capture plain ints before the session closes -- accessing ORM
        # attributes on a detached instance after the `async with` block
        # exits is unsafe under async SQLAlchemy.
        dataset_id = dataset.id
        experiment_id = experiment.id
        run_1_id = runs[0].id
        run_2_id = runs[1].id

    await assign_exact_match_builtin_evaluator_to_dataset(
        dataset_id, name=Identifier(root="groundedness"), weight=3.0
    )
    await assign_exact_match_builtin_evaluator_to_dataset(
        dataset_id, name=Identifier(root="fluidity"), weight=1.0
    )

    return {"experiment_id": experiment_id, "run_1_id": run_1_id, "run_2_id": run_2_id}


class TestExperimentRunRating:
    async def test_rating_is_computed_and_renormalized_per_run(
        self,
        gql_client: AsyncGraphQLClient,
        experiment_with_weighted_evaluators: dict[str, int],
    ) -> None:
        run_1_gid = str(
            GlobalID(type_name="ExperimentRun", node_id=str(experiment_with_weighted_evaluators["run_1_id"]))
        )
        run_2_gid = str(
            GlobalID(type_name="ExperimentRun", node_id=str(experiment_with_weighted_evaluators["run_2_id"]))
        )
        query = """
          query ($id: ID!) {
            node(id: $id) {
              ... on ExperimentRun {
                rating {
                  score
                  band
                  breakdown { name score weight weightShare contribution }
                }
              }
            }
          }
        """
        response = await gql_client.execute(query, {"id": run_1_gid})
        assert not response.errors
        assert response.data == {
            "node": {
                "rating": {
                    "score": 0.75,
                    "band": "ready",
                    "breakdown": [
                        {
                            "name": "groundedness",
                            "score": 1.0,
                            "weight": 3.0,
                            "weightShare": 0.75,
                            "contribution": 0.75,
                        },
                        {
                            "name": "fluidity",
                            "score": 0.0,
                            "weight": 1.0,
                            "weightShare": 0.25,
                            "contribution": 0.0,
                        },
                    ],
                }
            }
        }

        response = await gql_client.execute(query, {"id": run_2_gid})
        assert not response.errors
        rating = response.data["node"]["rating"]
        assert rating["score"] == 0.0
        assert rating["band"] == "needs_rework"
        assert [b["name"] for b in rating["breakdown"]] == ["groundedness"]
```

This test needs `Identifier` imported — add `from phoenix.db.types.identifier import Identifier` to the imports at the top of `tests/unit/server/api/types/test_Experiment.py`.

- [ ] **Step 3: Run the test to verify it fails**

Run: `uv run pytest tests/unit/server/api/types/test_Experiment.py -v -k TestExperimentRunRating`
Expected: FAIL — GraphQL error `Cannot query field "rating" on type "ExperimentRun"`.

- [ ] **Step 4: Implement the data loader**

Create `src/phoenix/server/api/dataloaders/experiment_run_ratings.py`:

```python
from collections import defaultdict
from typing import Optional

from sqlalchemy import select
from strawberry.dataloader import DataLoader
from typing_extensions import TypeAlias

from phoenix.db import models
from phoenix.server.api.helpers.experiment_rating import compute_example_rating
from phoenix.server.api.types.ExperimentRating import ExampleRating, RatingBreakdownEntry
from phoenix.server.types import DbSessionFactory

ExperimentRunID: TypeAlias = int
Key: TypeAlias = ExperimentRunID
Result: TypeAlias = Optional[ExampleRating]


class ExperimentRunRatingsDataLoader(DataLoader[Key, Result]):
    def __init__(self, db: DbSessionFactory) -> None:
        super().__init__(load_fn=self._load_fn)
        self._db = db

    async def _load_fn(self, keys: list[Key]) -> list[Result]:
        run_ids = keys
        async with self._db.read() as session:
            run_rows = (
                await session.execute(
                    select(models.ExperimentRun.id, models.Experiment.dataset_id)
                    .join(
                        models.Experiment,
                        models.ExperimentRun.experiment_id == models.Experiment.id,
                    )
                    .where(models.ExperimentRun.id.in_(run_ids))
                )
            ).all()
            dataset_id_by_run: dict[int, int] = {row.id: row.dataset_id for row in run_rows}
            dataset_ids = set(dataset_id_by_run.values())

            weights_by_dataset: defaultdict[int, dict[str, float]] = defaultdict(dict)
            if dataset_ids:
                weight_rows = await session.execute(
                    select(
                        models.DatasetEvaluators.dataset_id,
                        models.DatasetEvaluators.name,
                        models.DatasetEvaluators.weight,
                    ).where(
                        models.DatasetEvaluators.dataset_id.in_(dataset_ids),
                        models.DatasetEvaluators.weight.is_not(None),
                    )
                )
                for row in weight_rows:
                    weights_by_dataset[row.dataset_id][row.name.root] = row.weight

            scores_by_run: defaultdict[int, dict[str, Optional[float]]] = defaultdict(dict)
            score_rows = await session.execute(
                select(
                    models.ExperimentRunAnnotation.experiment_run_id,
                    models.ExperimentRunAnnotation.name,
                    models.ExperimentRunAnnotation.score,
                ).where(models.ExperimentRunAnnotation.experiment_run_id.in_(run_ids))
            )
            for row in score_rows:
                scores_by_run[row.experiment_run_id][row.name] = row.score

        results: list[Result] = []
        for run_id in run_ids:
            dataset_id = dataset_id_by_run.get(run_id)
            weights = weights_by_dataset.get(dataset_id, {}) if dataset_id is not None else {}
            rating = compute_example_rating(scores_by_run.get(run_id, {}), weights)
            if rating is None:
                results.append(None)
                continue
            results.append(
                ExampleRating(
                    score=rating.score,
                    band=rating.band,
                    breakdown=[
                        RatingBreakdownEntry(
                            name=b.name,
                            score=b.score,
                            weight=b.weight,
                            weight_share=b.weight_share,
                            contribution=b.contribution,
                        )
                        for b in rating.breakdown
                    ],
                )
            )
        return results
```

- [ ] **Step 5: Register the loader**

In `src/phoenix/server/api/dataloaders/__init__.py`:

Add the import after the `experiment_repeated_run_groups` import (after line 50):

```python
from .experiment_run_ratings import ExperimentRunRatingsDataLoader
```

Add the field declaration after `experiment_run_counts: ExperimentRunCountsDataLoader` (after line 206):

```python
    experiment_run_ratings: ExperimentRunRatingsDataLoader
```

Add the instantiation after `experiment_run_counts=ExperimentRunCountsDataLoader(db),` (after line 367):

```python
        experiment_run_ratings=ExperimentRunRatingsDataLoader(db),
```

- [ ] **Step 6: Add the `rating` field to `ExperimentRun`**

In `src/phoenix/server/api/types/ExperimentRun.py`, add this import alongside the existing ones (near line 21):

```python
from phoenix.server.api.types.ExperimentRating import ExampleRating
```

Add this field to the `ExperimentRun` class, after `annotations` (after line 143, before `trace`):

```python
    @strawberry.field
    async def rating(self, info: Info[Context, None]) -> Optional[ExampleRating]:
        return await info.context.data_loaders.experiment_run_ratings.load(self.id)
```

- [ ] **Step 7: Run the test to verify it passes**

Run: `uv run pytest tests/unit/server/api/types/test_Experiment.py -v -k TestExperimentRunRating`
Expected: PASS.

- [ ] **Step 8: Regenerate the GraphQL schema snapshot and run the full mutation/type test files to check for regressions**

Run the schema-export command from Task 3 Step 6, then:
`uv run pytest tests/unit/server/api/types/test_Experiment.py tests/unit/server/api/mutations/test_evaluator_mutations.py -v`
Expected: all PASS.

- [ ] **Step 9: Commit**

```bash
git add src/phoenix/server/api/dataloaders/experiment_run_ratings.py src/phoenix/server/api/dataloaders/__init__.py src/phoenix/server/api/types/ExperimentRun.py tests/unit/server/api/types/test_Experiment.py tests/unit/server/api/conftest.py app/schema.graphql
git commit -m "feat(api): add ExperimentRun.rating field"
```

---

### Task 6: `Experiment.rating` (per-experiment rating)

**Files:**
- Create: `src/phoenix/server/api/dataloaders/experiment_ratings.py`
- Modify: `src/phoenix/server/api/dataloaders/__init__.py`
- Modify: `src/phoenix/server/api/types/Experiment.py`
- Test: `tests/unit/server/api/types/test_Experiment.py`

**Interfaces:**
- Consumes: `compute_example_rating`, `compute_experiment_rating` (Task 2), `ExperimentRating` GraphQL type (Task 3), the same `experiment_with_weighted_evaluators` fixture (Task 5).
- Produces: `ExperimentRatingsDataLoader` (batches by `experiment_id: int`, returns `Optional[ExperimentRating]`), registered on `context.data_loaders.experiment_ratings`. `Experiment.rating: Optional[ExperimentRating]` GraphQL field.
- Consumed by: Task 8 (frontend `ExperimentsTable.tsx`, `ExperimentDetailsDialog.tsx`).

- [ ] **Step 1: Write the failing test**

Add to `tests/unit/server/api/types/test_Experiment.py`:

```python
class TestExperimentRating:
    async def test_experiment_rating_is_mean_of_run_ratings(
        self,
        gql_client: AsyncGraphQLClient,
        experiment_with_weighted_evaluators: dict[str, int],
    ) -> None:
        experiment_gid = str(
            GlobalID(
                type_name="Experiment",
                node_id=str(experiment_with_weighted_evaluators["experiment_id"]),
            )
        )
        query = """
          query ($id: ID!) {
            node(id: $id) {
              ... on Experiment {
                rating { score band nExamplesRated nExamplesTotal }
              }
            }
          }
        """
        response = await gql_client.execute(query, {"id": experiment_gid})
        assert not response.errors
        # run 1 rating = 0.75, run 2 rating = 0.0 -> mean 0.375
        assert response.data == {
            "node": {
                "rating": {
                    "score": 0.375,
                    "band": "needs_rework",
                    "nExamplesRated": 2,
                    "nExamplesTotal": 2,
                }
            }
        }

    async def test_experiment_rating_is_null_without_weighted_evaluators(
        self,
        gql_client: AsyncGraphQLClient,
        dataset_with_experiment_runs: None,
    ) -> None:
        experiment_gid = str(GlobalID(type_name="Experiment", node_id="1"))
        query = """
          query ($id: ID!) {
            node(id: $id) {
              ... on Experiment { rating { score } }
            }
          }
        """
        response = await gql_client.execute(query, {"id": experiment_gid})
        assert not response.errors
        assert response.data == {"node": {"rating": None}}
```

The second test reuses the existing `dataset_with_experiment_runs` fixture (already defined at `tests/unit/server/api/types/test_Experiment.py:1137`), which has runs/annotations but no `DatasetEvaluators` weights configured — confirming the "empty weights = feature off" behavior end to end.

- [ ] **Step 2: Run the tests to verify they fail**

Run: `uv run pytest tests/unit/server/api/types/test_Experiment.py -v -k TestExperimentRating`
Expected: FAIL — GraphQL error `Cannot query field "rating" on type "Experiment"`.

- [ ] **Step 3: Implement the data loader**

Create `src/phoenix/server/api/dataloaders/experiment_ratings.py`:

```python
from collections import defaultdict
from typing import Optional

from sqlalchemy import select
from strawberry.dataloader import DataLoader
from typing_extensions import TypeAlias

from phoenix.db import models
from phoenix.server.api.helpers.experiment_rating import (
    compute_example_rating,
    compute_experiment_rating,
)
from phoenix.server.api.types.ExperimentRating import ExperimentRating
from phoenix.server.types import DbSessionFactory

ExperimentID: TypeAlias = int
Key: TypeAlias = ExperimentID
Result: TypeAlias = Optional[ExperimentRating]


class ExperimentRatingsDataLoader(DataLoader[Key, Result]):
    def __init__(self, db: DbSessionFactory) -> None:
        super().__init__(load_fn=self._load_fn)
        self._db = db

    async def _load_fn(self, keys: list[Key]) -> list[Result]:
        experiment_ids = keys
        async with self._db.read() as session:
            experiment_rows = await session.execute(
                select(models.Experiment.id, models.Experiment.dataset_id).where(
                    models.Experiment.id.in_(experiment_ids)
                )
            )
            dataset_id_by_experiment: dict[int, int] = {
                row.id: row.dataset_id for row in experiment_rows
            }
            dataset_ids = set(dataset_id_by_experiment.values())

            weights_by_dataset: defaultdict[int, dict[str, float]] = defaultdict(dict)
            if dataset_ids:
                weight_rows = await session.execute(
                    select(
                        models.DatasetEvaluators.dataset_id,
                        models.DatasetEvaluators.name,
                        models.DatasetEvaluators.weight,
                    ).where(
                        models.DatasetEvaluators.dataset_id.in_(dataset_ids),
                        models.DatasetEvaluators.weight.is_not(None),
                    )
                )
                for row in weight_rows:
                    weights_by_dataset[row.dataset_id][row.name.root] = row.weight

            run_rows = await session.execute(
                select(models.ExperimentRun.id, models.ExperimentRun.experiment_id).where(
                    models.ExperimentRun.experiment_id.in_(experiment_ids)
                )
            )
            run_ids_by_experiment: defaultdict[int, list[int]] = defaultdict(list)
            all_run_ids: list[int] = []
            for row in run_rows:
                run_ids_by_experiment[row.experiment_id].append(row.id)
                all_run_ids.append(row.id)

            scores_by_run: defaultdict[int, dict[str, Optional[float]]] = defaultdict(dict)
            if all_run_ids:
                score_rows = await session.execute(
                    select(
                        models.ExperimentRunAnnotation.experiment_run_id,
                        models.ExperimentRunAnnotation.name,
                        models.ExperimentRunAnnotation.score,
                    ).where(models.ExperimentRunAnnotation.experiment_run_id.in_(all_run_ids))
                )
                for row in score_rows:
                    scores_by_run[row.experiment_run_id][row.name] = row.score

        results: list[Result] = []
        for experiment_id in experiment_ids:
            dataset_id = dataset_id_by_experiment.get(experiment_id)
            weights = weights_by_dataset.get(dataset_id, {}) if dataset_id is not None else {}
            example_ratings = [
                compute_example_rating(scores_by_run.get(run_id, {}), weights)
                for run_id in run_ids_by_experiment.get(experiment_id, [])
            ]
            rating = compute_experiment_rating(example_ratings)
            if rating is None:
                results.append(None)
                continue
            results.append(
                ExperimentRating(
                    score=rating.score,
                    band=rating.band,
                    n_examples_rated=rating.n_examples_rated,
                    n_examples_total=rating.n_examples_total,
                )
            )
        return results
```

- [ ] **Step 4: Register the loader**

In `src/phoenix/server/api/dataloaders/__init__.py`:

Import, after the `experiment_run_ratings` import added in Task 5:

```python
from .experiment_ratings import ExperimentRatingsDataLoader
```

(Keep alphabetical order: `experiment_ratings` sorts before `experiment_repeated_run_group_annotation_summaries`... actually `experiment_ratings` > `experiment_repeated_run_group...` alphabetically since `rat` > `rep`? No: 'a' < 'e', so `experiment_ratings` sorts *before* `experiment_repeated_run_groups`. Place the import line right before `from .experiment_repeated_run_group_annotation_summaries import (` at line 47.)

Field declaration, after `experiment_jobs: ExperimentJobsDataLoader` (after line 196):

```python
    experiment_ratings: ExperimentRatingsDataLoader
```

Instantiation, after `experiment_jobs=ExperimentJobsDataLoader(db),` (after line 357):

```python
        experiment_ratings=ExperimentRatingsDataLoader(db),
```

- [ ] **Step 5: Add the `rating` field to `Experiment`**

In `src/phoenix/server/api/types/Experiment.py`, add this import alongside the existing ones (near line 23):

```python
from phoenix.server.api.types.ExperimentRating import ExperimentRating
```

Add this field after `annotation_summaries` (after line 328, before `error_rate`):

```python
    @strawberry.field
    async def rating(self, info: Info[Context, None]) -> Optional[ExperimentRating]:
        return await info.context.data_loaders.experiment_ratings.load(self.id)
```

- [ ] **Step 6: Run the tests to verify they pass**

Run: `uv run pytest tests/unit/server/api/types/test_Experiment.py -v -k TestExperimentRating`
Expected: PASS.

- [ ] **Step 7: Regenerate the GraphQL schema and run the full backend test suite for this area**

Run the schema-export command, then:
`uv run pytest tests/unit/server/api/types/test_Experiment.py tests/unit/server/api/mutations/test_evaluator_mutations.py tests/unit/server/api/helpers/test_experiment_rating.py tests/unit/db/test_dataset_evaluators_weight.py -v`
Expected: all PASS.

- [ ] **Step 8: Commit**

```bash
git add src/phoenix/server/api/dataloaders/experiment_ratings.py src/phoenix/server/api/dataloaders/__init__.py src/phoenix/server/api/types/Experiment.py tests/unit/server/api/types/test_Experiment.py app/schema.graphql
git commit -m "feat(api): add Experiment.rating field"
```

---

### Task 7: Frontend — set evaluator weight (dialog + column)

**Files:**
- Create: `app/src/components/core/badge/RatingBadge.tsx`
- Create: `app/src/pages/dataset/evaluators/SetDatasetEvaluatorWeightDialog.tsx`
- Modify: `app/src/pages/dataset/evaluators/DatasetEvaluatorActionMenu.tsx`
- Modify: `app/src/pages/evaluators/DatasetEvaluatorsTable.tsx` (the base table, add "weight" column + fragment field)
- Test: `app/src/components/core/badge/__tests__/RatingBadge.test.tsx`

**Interfaces:**
- Consumes: `setDatasetEvaluatorWeight` mutation (Task 4), `DatasetEvaluator.weight` field (Task 3).
- Produces: `RatingBadge({ score, band }: { score: number; band: "ready" | "needs_tweaking" | "needs_rework" })` — a shared component reused in Tasks 8 and 9.

- [ ] **Step 1: Regenerate Relay types for the new GraphQL fields**

Before writing frontend code, run the codegen so the generated types used below exist. From `app/`: `pnpm relay` (check `app/package.json`'s `scripts` for the exact script name first via `grep -n '"relay"\|"graphql"' app/package.json`; use whatever it reveals — this project regenerates Relay `__generated__` artifacts from the schema file updated in Tasks 3/4/5/6).

- [ ] **Step 2: Write the failing test for `RatingBadge`**

Create `app/src/components/core/badge/__tests__/RatingBadge.test.tsx`:

```tsx
import { render, screen } from "@testing-library/react";

import { RatingBadge } from "@phoenix/components/core/badge/RatingBadge";

describe("RatingBadge", () => {
  it("renders the score as a rounded percent", () => {
    render(<RatingBadge score={0.75} band="ready" />);
    expect(screen.getByText("75%")).toBeInTheDocument();
  });

  it.each([
    ["ready", "success"],
    ["needs_tweaking", "warning"],
    ["needs_rework", "danger"],
  ] as const)("maps band %s to badge variant %s", (band, variant) => {
    render(<RatingBadge score={0.5} band={band} />);
    const badge = screen.getByText("50%").closest(".badge");
    expect(badge).toHaveAttribute("data-variant", variant);
  });
});
```

- [ ] **Step 3: Run the test to verify it fails**

Run: `cd app && pnpm vitest run src/components/core/badge/__tests__/RatingBadge.test.tsx`
Expected: FAIL — module `@phoenix/components/core/badge/RatingBadge` not found.

- [ ] **Step 4: Implement `RatingBadge`**

Create `app/src/components/core/badge/RatingBadge.tsx`. Note `band` is typed as plain `string`, not a literal union: the GraphQL field (`Experiment.rating.band` / `ExperimentRun.rating.band`) is declared as `String` in Task 3, so Relay codegen produces `string` for it, not a union — a stricter prop type would fail to typecheck against that generated type. The component instead validates the value at runtime and falls back to the neutral "default" badge variant for anything unrecognized:

```tsx
import { Badge } from "@phoenix/components/core/badge/Badge";

export type RatingBand = "ready" | "needs_tweaking" | "needs_rework";

const VARIANT_BY_BAND: Record<RatingBand, "success" | "warning" | "danger"> = {
  ready: "success",
  needs_tweaking: "warning",
  needs_rework: "danger",
};

const LABEL_BY_BAND: Record<RatingBand, string> = {
  ready: "Ready",
  needs_tweaking: "Needs Tweaking",
  needs_rework: "Needs Rework",
};

function isRatingBand(value: string): value is RatingBand {
  return value === "ready" || value === "needs_tweaking" || value === "needs_rework";
}

export function RatingBadge({
  score,
  band,
  showLabel = false,
}: {
  score: number;
  /** Plain string from the GraphQL API -- see note above. */
  band: string;
  showLabel?: boolean;
}) {
  const percent = Math.round(score * 100);
  const knownBand = isRatingBand(band) ? band : null;
  return (
    <Badge variant={knownBand ? VARIANT_BY_BAND[knownBand] : "default"}>
      {`${percent}%`}
      {showLabel && knownBand ? ` · ${LABEL_BY_BAND[knownBand]}` : null}
    </Badge>
  );
}
```

- [ ] **Step 5: Run the test to verify it passes**

Run: `cd app && pnpm vitest run src/components/core/badge/__tests__/RatingBadge.test.tsx`
Expected: PASS.

- [ ] **Step 6: Build the weight-setting dialog**

Create `app/src/pages/dataset/evaluators/SetDatasetEvaluatorWeightDialog.tsx`, modeled directly on `DeleteDatasetEvaluatorDialog.tsx` (same file, same imports style):

```tsx
import { startTransition, useCallback, useState } from "react";
import { graphql, useMutation } from "react-relay";

import {
  Button,
  Dialog,
  FieldError,
  Flex,
  Input,
  Label,
  Modal,
  ModalOverlay,
  NumberField,
  Text,
  View,
} from "@phoenix/components";
import {
  DialogCloseButton,
  DialogContent,
  DialogHeader,
  DialogTitle,
  DialogTitleExtra,
} from "@phoenix/components/core/dialog";
import { useNotifySuccess } from "@phoenix/contexts";
import { getErrorMessagesFromRelayMutationError } from "@phoenix/utils/errorUtils";

import type { SetDatasetEvaluatorWeightDialogMutation } from "./__generated__/SetDatasetEvaluatorWeightDialogMutation.graphql";

export type SetDatasetEvaluatorWeightDialogProps = {
  datasetEvaluatorId: string;
  evaluatorName: string;
  currentWeight: number | null;
  isOpen?: boolean;
  onOpenChange?: (isOpen: boolean) => void;
};

export function SetDatasetEvaluatorWeightDialog({
  datasetEvaluatorId,
  evaluatorName,
  currentWeight,
  isOpen,
  onOpenChange,
}: SetDatasetEvaluatorWeightDialogProps) {
  const notifySuccess = useNotifySuccess();
  const [weight, setWeight] = useState<number | null>(currentWeight);
  const [error, setError] = useState<string | null>(null);

  const [commitSetWeight, isCommitting] =
    useMutation<SetDatasetEvaluatorWeightDialogMutation>(graphql`
      mutation SetDatasetEvaluatorWeightDialogMutation(
        $input: SetDatasetEvaluatorWeightInput!
      ) {
        setDatasetEvaluatorWeight(input: $input) {
          evaluator {
            id
            weight
          }
        }
      }
    `);

  const handleSave = useCallback(() => {
    setError(null);
    startTransition(() => {
      commitSetWeight({
        variables: {
          input: { datasetEvaluatorId, weight: weight ?? null },
        },
        onCompleted: () => {
          notifySuccess({
            title: "Weight updated",
            message: `"${evaluatorName}" weight updated.`,
          });
          onOpenChange?.(false);
        },
        onError: (mutationError) => {
          const formatted = getErrorMessagesFromRelayMutationError(mutationError);
          setError(formatted?.[0] ?? mutationError.message);
        },
      });
    });
  }, [commitSetWeight, datasetEvaluatorId, weight, evaluatorName, notifySuccess, onOpenChange]);

  return (
    <ModalOverlay isOpen={isOpen} onOpenChange={onOpenChange}>
      <Modal size="S">
        <Dialog>
          <DialogContent>
            <DialogHeader>
              <DialogTitle>Set Rating Weight</DialogTitle>
              <DialogTitleExtra>
                <DialogCloseButton />
              </DialogTitleExtra>
            </DialogHeader>
            <View padding="size-200">
              <Flex direction="column" gap="size-100">
                {error && <Text color="danger">{error}</Text>}
                <Text size="S" color="text-700">
                  {`How much "${evaluatorName}" counts toward this dataset's weighted rating. Leave blank to exclude it.`}
                </Text>
                <NumberField
                  value={weight ?? undefined}
                  minValue={0}
                  onChange={(value) =>
                    setWeight(Number.isNaN(value) ? null : value)
                  }
                >
                  <Label>Weight</Label>
                  <Input />
                  <FieldError />
                </NumberField>
              </Flex>
            </View>
            <View
              paddingEnd="size-200"
              paddingTop="size-100"
              paddingBottom="size-100"
              borderTopColor="default"
              borderTopWidth="thin"
            >
              <Flex direction="row" justifyContent="end" gap="size-100">
                <Button size="S" onPress={() => onOpenChange?.(false)}>
                  Cancel
                </Button>
                <Button
                  variant="primary"
                  size="S"
                  onPress={handleSave}
                  isDisabled={isCommitting}
                >
                  Save
                </Button>
              </Flex>
            </View>
          </DialogContent>
        </Dialog>
      </Modal>
    </ModalOverlay>
  );
}
```

- [ ] **Step 7: Wire the dialog into the action menu**

In `app/src/pages/dataset/evaluators/DatasetEvaluatorActionMenu.tsx`:
- Add `WEIGHT = "weight"` to the `DatasetEvaluatorAction` enum (after `EDIT`).
- Add a `currentWeight: number | null` prop to the component's props type and destructuring.
- Add `const [isWeightDialogOpen, setIsWeightDialogOpen] = useState(false);`.
- Add a `case DatasetEvaluatorAction.WEIGHT: setIsWeightDialogOpen(true); break;` to the `onAction` switch.
- Add a new `<MenuItem id={DatasetEvaluatorAction.WEIGHT}>` (same `Flex`/`Icon`/`Text` shape as the existing `EDIT`/`DELETE` items, using `Icons.Scale` — already imported elsewhere in this codebase per the empty-state icon seen in `DatasetEvaluatorsTable.tsx:133` — with label `"Set Weight"`) right after the `EDIT` item.
- Render `<SetDatasetEvaluatorWeightDialog datasetEvaluatorId={datasetEvaluatorId} evaluatorName={evaluatorName} currentWeight={currentWeight} isOpen={isWeightDialogOpen} onOpenChange={setIsWeightDialogOpen} />` alongside the existing `Edit*Slideover`/`DeleteDatasetEvaluatorDialog` renders, inside the `<StopPropagation>` wrapper. Import it: `import { SetDatasetEvaluatorWeightDialog } from "./SetDatasetEvaluatorWeightDialog";`.

- [ ] **Step 8: Add `weight` to the row fragment and table column, and thread `currentWeight` through**

In `app/src/pages/evaluators/DatasetEvaluatorsTable.tsx`:
- In the `readRow` fragment (starting line 208), add `weight` as a top-level field, right after `description` (after line 211):
  ```
        description
        weight
        updatedAt
  ```
- Add a new column to the `columns` array (in the `useMemo` starting line 331), right after the `"description"` column (after line 360):
  ```tsx
      {
        header: "weight",
        accessorKey: "weight",
        size: 90,
        enableSorting: false,
        cell: ({ getValue }) => {
          const value = getValue() as number | null;
          return <Text color={value == null ? "text-700" : undefined}>{value ?? "unweighted"}</Text>;
        },
      },
  ```
  (`Text` is already imported at the top of this file, line 24.)
- Pass `currentWeight={row.original.weight}` to the existing `<DatasetEvaluatorActionMenu ... />` call in the `"actions"` column (around line 469-477).

- [ ] **Step 9: Regenerate Relay types again to pick up the fragment change**

Run the same command as Step 1.

- [ ] **Step 10: Manually verify in the dev server**

Run `make dev` (or whatever `make help` shows as the frontend+backend dev target — confirm via `grep -A2 "^dev:" Makefile`), open a dataset's Evaluators tab, open the action menu on an evaluator row, choose "Set Weight", set a value, save, and confirm the "weight" column updates and the value persists across a page refresh.

- [ ] **Step 11: Commit**

```bash
git add app/src/components/core/badge/RatingBadge.tsx app/src/components/core/badge/__tests__/RatingBadge.test.tsx app/src/pages/dataset/evaluators/SetDatasetEvaluatorWeightDialog.tsx app/src/pages/dataset/evaluators/DatasetEvaluatorActionMenu.tsx app/src/pages/evaluators/DatasetEvaluatorsTable.tsx app/src/**/__generated__
git commit -m "feat(app): add evaluator weight-setting dialog and weight column"
```

---

### Task 8: Frontend — rating in the experiments list and detail view

**Files:**
- Modify: `app/src/pages/experiments/ExperimentsTable.tsx`
- Modify: `app/src/pages/experiments/ExperimentDetailsDialog.tsx`

**Interfaces:**
- Consumes: `Experiment.rating` (Task 6), `RatingBadge` (Task 7).

- [ ] **Step 1: Add `rating` to the experiments list query and a "Rating" column**

In `app/src/pages/experiments/ExperimentsTable.tsx`:
- In the GraphQL fragment (the block containing `annotationSummaries { ... }` at line 252-257), add right after it:
  ```
                rating {
                  score
                  band
                  nExamplesRated
                  nExamplesTotal
                }
  ```
- Add a new column to `baseColumns` (after the `"splits"` column, after line 441):
  ```tsx
      {
        header: "rating",
        accessorKey: "rating",
        size: 110,
        enableSorting: false,
        cell: ({ row }) => {
          const rating = row.original.rating;
          if (!rating) {
            return <Text color="text-700">--</Text>;
          }
          return <RatingBadge score={rating.score} band={rating.band} />;
        },
      },
  ```
- Add the import: `import { RatingBadge } from "@phoenix/components/core/badge/RatingBadge";`.

- [ ] **Step 2: Regenerate Relay types**

Same codegen command as Task 7 Step 1.

- [ ] **Step 3: Write a component test for the new column**

Find the existing test file for this table (`grep -rn "ExperimentsTable" app/src/pages/experiments/__tests__ 2>/dev/null`). If one exists, add a case asserting that a row with `rating: {score: 0.9, band: "ready", ...}` renders a badge showing `"90%"`, and a row with `rating: null` renders `"--"`, following that file's existing mock-data and render conventions exactly (read the file first to match its patterns — don't invent a different testing approach for this one column). If no such test file exists, skip this step (this table's rendering is otherwise covered by Playwright E2E per Task 8 Step 5, and inventing a first unit-test harness for a table this large is out of scope for this plan).

- [ ] **Step 4: Add a "Rating" row to the experiment detail Overview panel**

In `app/src/pages/experiments/ExperimentDetailsDialog.tsx`:
- Add `rating { score band nExamplesRated nExamplesTotal }` to the GraphQL query's `experiment` selection (after `averageRunLatencyMs` at line 418).
- Add the import: `import { RatingBadge } from "@phoenix/components/core/badge/RatingBadge";`.
- Add a new `DetailRow` in the Overview `DisclosurePanel` (after the `"Total Tokens"` row, after line 606):
  ```tsx
                {experiment.rating != null && (
                  <DetailRow label="Rating">
                    <Flex direction="row" gap="size-100" alignItems="center">
                      <RatingBadge
                        score={experiment.rating.score}
                        band={experiment.rating.band}
                        showLabel
                      />
                      <Text size="S" color="text-700">
                        {`${experiment.rating.nExamplesRated} / ${experiment.rating.nExamplesTotal} examples rated`}
                      </Text>
                    </Flex>
                  </DetailRow>
                )}
  ```

- [ ] **Step 5: Manually verify in the dev server**

With the dev server running (Task 7 Step 10), configure weights on two of a dataset's evaluators (via the UI from Task 7), run or re-open an experiment against that dataset, and confirm: the experiments list shows a rating badge in the new column, and the experiment detail slideover's Overview panel shows the "Rating" row with the matching score/band and example count.

- [ ] **Step 6: Commit**

```bash
git add app/src/pages/experiments/ExperimentsTable.tsx app/src/pages/experiments/ExperimentDetailsDialog.tsx app/src/**/__generated__
git commit -m "feat(app): show experiment rating in the experiments table and detail view"
```

---

### Task 9: Frontend — per-example rating in the compare table

**Files:**
- Modify: `app/src/pages/experiment/ExperimentCompareTable.tsx`

**Interfaces:**
- Consumes: `ExperimentRun.rating` (Task 5), `RatingBadge` (Task 7).

- [ ] **Step 1: Add `rating` to the per-run GraphQL selection**

In `app/src/pages/experiment/ExperimentCompareTable.tsx`, in the `runs { ... }` selection (lines 180-213), add right after `costSummary { total { tokens cost } }` (after line 195):
  ```
                    rating {
                      score
                      band
                      breakdown { name score weight weightShare contribution }
                    }
  ```

- [ ] **Step 2: Regenerate Relay types**

Same codegen command as Task 7 Step 1.

- [ ] **Step 3: Render the badge with a breakdown tooltip in `ExperimentRunOutputCell`**

In the same file, in `ExperimentRunOutputCell` (function starting at line 902), extend the `runControls` JSX (defined at line 947-996) to include the rating badge before the repetition selector:

```tsx
  const runControls = (
    <>
      {run?.rating ? (
        <TooltipTrigger>
          <RatingBadge score={run.rating.score} band={run.rating.band} />
          <Tooltip>
            <TooltipArrow />
            <Flex direction="column" gap="size-50">
              {run.rating.breakdown.map((entry) => (
                <Flex key={entry.name} direction="row" gap="size-100" justifyContent="space-between">
                  <Text size="XS">{entry.name}</Text>
                  <Text size="XS" color="text-700">
                    {`${entry.score.toFixed(2)} × ${Math.round(entry.weightShare * 100)}% = ${entry.contribution.toFixed(2)}`}
                  </Text>
                </Flex>
              ))}
            </Flex>
          </Tooltip>
        </TooltipTrigger>
      ) : null}
      {experimentRepetitionCount > 1 ? (
        <ExperimentRepetitionSelector
          repetitionNumber={selectedRepetitionNumber}
          totalRepetitions={experimentRepetitionCount}
          setRepetitionNumber={setSelectedRepetitionNumber}
        />
      ) : null}
      ...
```

(Keep the rest of `runControls` — the expand/trace `TooltipTrigger`/`IconButton` blocks — exactly as they are; this only prepends the rating badge. `run` is already in scope as `const run: ExperimentRun | null = runsByRepetitionNumber[selectedRepetitionNumber];`, defined above `runControls` at line 941-942, so add a null-guard as shown since `run` can be `null`.)

Add the import: `import { RatingBadge } from "@phoenix/components/core/badge/RatingBadge";`. Confirm `TooltipTrigger`, `Tooltip`, `TooltipArrow`, `Flex`, `Text` are already imported in this file (they are — `TooltipTrigger`/`Tooltip`/`TooltipArrow` are already used a few lines below at 956-971).

- [ ] **Step 4: Manually verify in the dev server**

With weighted evaluators configured (from Task 7/8's manual verification), open the experiment compare view for that experiment, and confirm each run cell shows a rating badge next to the repetition selector / expand button, and hovering it shows the per-indicator breakdown (name, score, weight share, contribution) matching the values from `Experiment.rating`'s constituent examples.

- [ ] **Step 5: Run the frontend lint/typecheck to catch anything missed**

Run: `cd app && pnpm lint && pnpm tsc --noEmit` (check `app/package.json` for the exact script names if these don't match).
Expected: no new errors.

- [ ] **Step 6: Commit**

```bash
git add app/src/pages/experiment/ExperimentCompareTable.tsx app/src/**/__generated__
git commit -m "feat(app): show per-run rating badge and breakdown in the experiment compare table"
```

---

## Post-plan validation

- [ ] Run the full backend unit test suite for touched areas one more time: `uv run pytest tests/unit/server/api/ tests/unit/db/ -k "rating or Rating or evaluator or Evaluator"`.
- [ ] Run `uv run mypy src/phoenix/server/api/helpers/experiment_rating.py src/phoenix/server/api/dataloaders/experiment_run_ratings.py src/phoenix/server/api/dataloaders/experiment_ratings.py` (or whatever `make help` shows as the typecheck target) to confirm the new pure module and loaders type-check cleanly.
- [ ] Confirm `app/schema.graphql` diffs contain exactly the additions described above (no accidental unrelated schema drift from a stale codegen run).
