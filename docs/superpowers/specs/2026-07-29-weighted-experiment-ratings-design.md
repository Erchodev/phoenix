# Weighted Experiment Ratings — Design

Date: 2026-07-29
Status: Approved (pending spec review)

## Motivation

An internal tool (`evalkit`, in a sibling repo) lets a project combine several
named evaluator scores into one weighted 0–1 "rating," per case and rolled up
to a project-level rating with a ready/needs-tweaking/needs-rework band. This
is genuinely missing from Phoenix: today each `DatasetEvaluators` row
produces its own independent `ExperimentAnnotationSummary` — there is no way
to say "groundedness matters 3x more than fluidity" and get one combined
score per example or per experiment.

Phoenix already has a first-class custom-evaluator creation flow
(`LLMEvaluator`/`CodeEvaluator`/`BuiltInEvaluator`, with full UI under
`app/src/components/dataset/Create*EvaluatorSlideover.tsx`). That satisfies
evalkit's "custom judge" concept already — this spec does **not** rebuild it.
The actual gap, and the scope of this spec, is **weighted rating
aggregation** across whatever evaluators are already attached to a dataset,
surfaced in the Experiments UI.

## Non-goals

- No new evaluator-authoring flow (already exists).
- No per-dataset configurable rating thresholds in v1 — fixed at
  `ready ≥ 0.8`, `needs_tweaking ≥ 0.5`, else `needs_rework`, matching
  evalkit's own defaults. Revisit only if requested later.
- No trace/span-level rating (evalkit also does this for live traces;
  Phoenix's experiments surface is the target here, not project traces).
- No change to how individual evaluators compute their own scores.

## Data model

Add one nullable column to `DatasetEvaluators`
(`src/phoenix/db/models.py:3136`):

```python
weight: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
```

- `NULL` (the default) = this evaluator is excluded from the rating
  computation — same "empty weights = feature off" opt-in convention
  evalkit uses. A dataset with no evaluator weights set never computes or
  shows a rating anywhere.
- The `DatasetEvaluators.name` field already is the per-dataset alias used
  as the annotation name (e.g. "groundedness") — this is exactly evalkit's
  "indicator name," so no new naming concept is introduced.
- A new Alembic migration adds the column (nullable, no backfill needed).

## Backend computation

New module `src/phoenix/server/api/helpers/experiment_rating.py`, pure
functions with no I/O (mirrors `evalkit.scoring.weighted_rating` exactly,
adapted to Phoenix's naming):

```python
def compute_example_rating(
    scores: dict[str, Optional[float]],  # {evaluator_name: score}
    weights: dict[str, float],           # {evaluator_name: weight}, weight > 0
) -> Optional[ExampleRating]: ...

def classify_band(score: float) -> Literal["ready", "needs_tweaking", "needs_rework"]: ...

def compute_experiment_rating(
    example_ratings: Iterable[Optional[ExampleRating]],
) -> Optional[ExperimentRating]: ...
```

Rules (identical to evalkit):
- Only evaluators with a non-null weight AND a non-null score for this
  example count. The weighted mean is renormalized over the weight of
  *present* indicators, not the full configured weight total — a missing
  field (e.g. no reference answer) doesn't drag the score down.
- `compute_example_rating` returns `None` (excluded, not scored as 0) when
  no weighted evaluator has a score for that example.
- `ExampleRating` carries `score`, `band`, and `breakdown`: one entry per
  present indicator (`name`, `score`, `weight`, `weight_share`,
  `contribution`), where `weight_share` is that indicator's share of the
  *renormalized* total and `contribution = score * weight_share` (so
  contributions sum to exactly `score`).
- `compute_experiment_rating` is the mean of every example's rating (a
  None-rated example is excluded from the mean, not counted as 0), plus
  `n_examples_rated` / `n_examples_total` and the overall band.

## GraphQL API

- `DatasetEvaluators.weight: Float` (nullable) — read/write. Extend the
  existing attach/edit mutations (`CreateLLMDatasetEvaluator`,
  `CreateCodeDatasetEvaluator`, `CreateDatasetBuiltinEvaluator`, and their
  `Edit*`/`Update*` counterparts) to accept an optional `weight` input.
- `Experiment.rating: ExperimentRating` — new type: `score: Float`,
  `band: String`, `nExamplesRated: Int`, `nExamplesTotal: Int`. Resolved via
  a data loader that reads the experiment's per-example annotation scores
  (same source `ExperimentAnnotationSummary` already reads) plus the
  dataset's evaluator weights. `null` when the dataset has no weighted
  evaluators.
- Per-example rating: add `rating: ExampleRating` (score, band,
  `breakdown: [RatingBreakdownEntry!]`) to the type backing
  `ExperimentCompareTable`'s per-example rows (`ExperimentRun` /
  equivalent — the type already exposing that example's `annotations`
  connection).

## Frontend

Styled with Phoenix's existing design tokens/components (`phoenix-design`
skill conventions) — no bespoke CSS in the evalkit style.

1. **`app/src/pages/dataset/evaluators/DatasetEvaluatorsTable.tsx`** — add an
   editable numeric "Weight" cell per attached evaluator row (empty by
   default = unweighted/excluded). Persists via the extended mutations
   above.
2. **`app/src/pages/experiments/ExperimentsTable.tsx`** — add a "Rating"
   column: a colored badge showing `score%` + band label (green
   ready/amber needs_tweaking/red needs_rework), using Phoenix's existing
   badge component and semantic color tokens. Blank when the experiment's
   dataset has no weighted evaluators.
3. **`app/src/pages/experiment/ExperimentDetailPage.tsx`** — a rating
   summary card near the top: score, band, "N of M examples rated," reusing
   existing stat/card components on the page.
4. **`app/src/pages/experiment/ExperimentCompareTable.tsx`** — a rating
   badge per example row, and a breakdown table (indicator / score / weight
   share / contribution) inside the existing per-example detail
   view/dialog, mirroring the annotations list already rendered there.

## Testing

- Backend: unit tests for `compute_example_rating` / `compute_experiment_rating`
  covering renormalization, missing-indicator exclusion, all-missing → `None`,
  and band boundaries — port evalkit's own test cases as a starting point
  (`tests/unit` in evalkit, if present) adapted to Phoenix's test layout.
- GraphQL: integration test that an experiment with weighted evaluators
  returns a correct `rating`, and one with no weights returns `null`.
- Frontend: component test for the weight input persisting, and a snapshot/
  interaction test for the rating badge rendering across bands.

## Open questions for implementation planning

- Exact name/shape of the per-example run type in the GraphQL schema that
  `ExperimentCompareTable` queries (confirm during planning — research
  found it referenced as the type behind `annotations`/`output` per example,
  full name TBD from `Experiment.py`).
- Whether the weight input belongs directly in
  `DatasetEvaluatorsTable.tsx` or in the evaluator's edit slideover — decide
  during planning based on where users would expect to tune it.
