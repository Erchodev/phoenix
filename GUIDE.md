# Weighted Experiment Ratings — Guide

This fork adds **weighted evaluator ratings** to Phoenix: assign an
importance weight to any evaluator attached to a dataset, and Phoenix
computes a single blended 0–100% "rating" (with a ready / needs-tweaking /
needs-rework band) per example and per experiment — plus the UI to set
weights and see the result.

None of this exists in upstream [`Arize-ai/phoenix`](https://github.com/Arize-ai/phoenix)
yet. This document covers what's new, how to run this fork yourself, and
how to actually use the feature end to end (custom judges, weights,
running an experiment, reading the rating).

Branch: [`feat/weighted-experiment-ratings`](https://github.com/Erchodev/phoenix/tree/feat/weighted-experiment-ratings)

---

## What's new

| Area | What it does |
|---|---|
| `DatasetEvaluators.weight` (DB + GraphQL) | A nullable weight on each evaluator attached to a dataset. `null`/unset = excluded from the rating — same opt-in convention as the feature overall: no weights configured, nothing changes. |
| `setDatasetEvaluatorWeight` mutation | Sets (or clears) a `DatasetEvaluator`'s weight. Deliberately a standalone mutation, not folded into evaluator create/update — weighting is orthogonal to how an evaluator is defined. |
| `run_weighted_experiment` / `async_run_weighted_experiment` (Python SDK) | One-call convenience in `phoenix.client.experiments`: pass a `weights={name: weight}` dict alongside your `task`/`evaluators` and it registers the weights *and* runs the experiment — no manual GraphQL needed. This is the easiest way in; see [Step 2](#step-2--set-weights-and-run-an-experiment-in-one-call). |
| `ExperimentRun.rating` | Per-example weighted rating: `score` (0–1), `band` (`ready` / `needs_tweaking` / `needs_rework`), and a `breakdown` (one entry per weighted indicator that had a score for that example: its own score, weight, weight *share*, and *contribution* to the final score). |
| `Experiment.rating` | The mean of every example's rating for that experiment, plus `nExamplesRated` / `nExamplesTotal`. |
| UI: weight dialog | Dataset → **Evaluators** tab → **⋮** on a row → **Set Weight**. New "weight" column in that table. |
| UI: rating column | Dataset → **Experiments** tab table gets a "rating" column (colored badge, score % + band). |
| UI: rating summary card | A big colored banner (green/amber/red by band) with the score, band label, and "N of M examples rated" — shown at the top of the **Compare** view and the experiment detail panel. |
| UI: per-run breakdown | Hovering a run's rating badge in the Compare view shows a small bar per indicator (score, weight share) instead of raw numbers. |

**Renormalization, precisely:** an example's rating is the weighted mean
of *only the indicators that have a score for that example*, weighted by
their configured weight. An indicator with no score for that example
(e.g. a correctness judge with no reference answer) is excluded, not
scored as zero — its weight doesn't count against the case. Band
thresholds are fixed: `score ≥ 0.8` → `ready`, `≥ 0.5` → `needs_tweaking`,
else `needs_rework` (not currently configurable — see
[Known limitations](#known-limitations)).

The pure computation lives in one dependency-free module:
[`src/phoenix/server/api/helpers/experiment_rating.py`](src/phoenix/server/api/helpers/experiment_rating.py).
Read it first if you want to understand the math without wading through
GraphQL/React plumbing.

---

## Migrating / running this fork yourself

### 1. Get the code

```bash
git clone --branch feat/weighted-experiment-ratings https://github.com/Erchodev/phoenix.git
cd phoenix
```

### 2. Build the frontend

The Python package serves a pre-built frontend from
`src/phoenix/server/static/` — it has to exist before you launch the
server, and it isn't checked in.

```bash
cd app
pnpm install
pnpm run build      # relay codegen + vite build -> ../src/phoenix/server/static
cd ..
```

### 3. Install the Python package

Pick whichever fits how you want to run it:

```bash
# Standalone dev environment for this repo
uv sync --extra dev

# OR: install this fork's Phoenix into another project's venv, editable,
# so that project's own `px.launch_app()` / `phoenix serve` picks it up
# instead of a pip-installed release version
pip install -e /path/to/this/phoenix/checkout
```

### 4. Launch it

```bash
# From this repo, using uv:
uv run phoenix serve

# Or from Python, in any project that imported it (e.g. the editable
# install above):
python -c "import phoenix as px; px.launch_app(use_temp_dir=False)"
```

`use_temp_dir=False` persists to `~/.phoenix/phoenix.db` (SQLite) across
restarts instead of starting empty every run — useful while you're
iterating.

**If you change frontend code:** re-run `pnpm run build` in `app/`, then
restart the Python process. Phoenix reads the built `index.html` once at
startup and caches it, so a running server won't pick up a new build
without a restart (a browser refresh alone isn't enough).

---

## Using it: custom judges, weights, and reading the rating

This is written assuming you already have a dataset of examples you want
to evaluate. If you don't, see
[Phoenix's own dataset docs](https://arize.com/docs/phoenix/datasets-and-experiments/overview-datasets)
— dataset creation itself is unchanged from upstream.

### Step 1 — Attach evaluators to the dataset

Also unchanged from upstream, just worth restating since weighting builds
on it directly: open your dataset → **Evaluators** tab → attach an
**LLM**, **Code**, or **Built-in** evaluator. Each one gets a
dataset-scoped *name* (e.g. `groundedness`) — that name is what weighting
keys off, and it's also the name any custom evaluator you pass to
`run_weighted_experiment` (see Step 2) must match.

### Step 2 — Set weights and run an experiment, in one call

The easiest path — and the recommended one — is the SDK helper, which
handles weight registration for you:

```python
from phoenix.client import AsyncClient
from phoenix.client.experiments import async_run_weighted_experiment

async def groundedness(output, input):
    # your own scoring logic — anything that returns a score 0-1
    ...
    return {"score": score, "label": label, "explanation": explanation}

client = AsyncClient(base_url="http://localhost:6006/")
dataset = await client.datasets.get_dataset(dataset="your-dataset-name")

await async_run_weighted_experiment(
    dataset=dataset,
    task=your_task_function,
    evaluators=[groundedness, correctness, context_relevance],
    weights={"groundedness": 3, "correctness": 3, "context_relevance": 1},
    client=client,
)
```

That's it — no GraphQL, no separate weight-setting step. `weights` keys
are indicator names; values are relative weights (only the *ratio*
matters, so `3`/`3`/`1` means the same thing as `30`/`30`/`10`). Leave a
scored indicator out of `weights` entirely to exclude it from the rating
while still letting it run and record its own score independently. A
sync `run_weighted_experiment` exists too, for non-`async` tasks/evaluators.

The important nuance: **the name Phoenix stores for each evaluator's
score is the Python function's `__name__`** (or an explicit name if you
pass evaluators as a `dict`) — that's what has to match a key in
`weights`. Under the hood, `run_weighted_experiment` creates a
lightweight placeholder `DatasetEvaluator` for any weighted name that
doesn't already have one (it doesn't have to be the thing that actually
produces the score — your own Python function does that) and calls
`setDatasetEvaluatorWeight` on it; it's idempotent, so calling it again
against the same dataset just updates the existing weights rather than
erroring.

A complete, runnable, **no-API-key-required** worked example lives at
[`examples/weighted_experiment_ratings/run_weighted_eval_example.py`](examples/weighted_experiment_ratings/run_weighted_eval_example.py).
With a Phoenix server from this fork running:

```bash
python examples/weighted_experiment_ratings/run_weighted_eval_example.py
```

It creates a tiny toy dataset, then calls `async_run_weighted_experiment`
with three heuristic evaluators (`keyword_coverage=3`, `on_topic=2`,
`conciseness=1`) and prints the URLs to view the result — end to end in a
few seconds, using plain Python heuristics instead of an LLM so there's
nothing to configure first.

### Step 3 — Alternatives (manual weight-setting, or evaluators run by Phoenix)

If you'd rather set weights via the UI: dataset → **Evaluators** tab →
**⋮** on a row → **Set Weight**. Or via GraphQL directly, if you want to
manage weights independently of running an experiment (e.g. from a CI
step, or before evaluators defined *in* Phoenix run automatically as part
of an experiment you launch from the UI's **Experiment** button):

```graphql
mutation {
  setDatasetEvaluatorWeight(
    input: { datasetEvaluatorId: "<DatasetEvaluator ID>", weight: 3.0 }
  ) {
    evaluator { id name weight }
  }
}
```

Pass `weight: null` to clear it. `set_dataset_evaluator_weights` /
`async_set_dataset_evaluator_weights` (same module as the helper above)
wrap this same call if you want the "just register weights" half without
also running the experiment — e.g. to weight evaluators that Phoenix
itself runs, rather than ones you pass in.

### Step 4 — Read the rating

- **Dataset → Experiments tab**: small colored badge in the new "rating"
  column (scroll right if your table is narrow).
- **Click an experiment's name → Compare view**: a big colored summary
  card at the top — score, band, "N of M examples rated".
- **Per example, in the Compare view**: hover a run's small rating badge
  to see the indicator-by-indicator breakdown (score, weight share, mini
  bar) that produced it.

Rating is `null` everywhere a dataset has no weighted evaluators — the
whole feature is opt-in per dataset, exactly like the rest of Phoenix's
evaluator system.

---

## GraphQL reference

```graphql
type RatingBreakdownEntry {
  name: String!
  score: Float!
  weight: Float!
  weightShare: Float!
  contribution: Float!
}

type ExampleRating {
  score: Float!
  band: String!
  breakdown: [RatingBreakdownEntry!]!
}

type ExperimentRating {
  score: Float!
  band: String!
  nExamplesRated: Int!
  nExamplesTotal: Int!
}

# On existing types:
extend type DatasetEvaluator { weight: Float }
extend type ExperimentRun    { rating: ExampleRating }
extend type Experiment       { rating: ExperimentRating }

input SetDatasetEvaluatorWeightInput {
  datasetEvaluatorId: ID!
  weight: Float          # null clears it
}
type SetDatasetEvaluatorWeightPayload {
  evaluator: DatasetEvaluator!
  query: Query!
}
```

Full schema: [`app/schema.graphql`](app/schema.graphql). Explore it live
at `http://localhost:6006/graphql` once the server is running.

---

## Architecture / file map

**Backend (Python)**

| File | Purpose |
|---|---|
| `src/phoenix/db/models.py` | `DatasetEvaluators.weight` column |
| `src/phoenix/db/migrations/versions/6c61ccbd1c1d_*.py` | Migration adding it |
| `src/phoenix/server/api/helpers/experiment_rating.py` | Pure weighted-rating math (no I/O) |
| `src/phoenix/server/api/dataloaders/experiment_run_ratings.py` | Batches `ExperimentRun.rating` |
| `src/phoenix/server/api/dataloaders/experiment_ratings.py` | Batches `Experiment.rating` |
| `src/phoenix/server/api/types/ExperimentRating.py` | GraphQL types: `ExampleRating`, `ExperimentRating`, `RatingBreakdownEntry` |
| `src/phoenix/server/api/types/Evaluator.py` | `DatasetEvaluator.weight` field |
| `src/phoenix/server/api/mutations/evaluator_mutations.py` | `setDatasetEvaluatorWeight` mutation |
| `packages/phoenix-client/src/phoenix/client/experiments/weighted.py` | SDK ergonomics: `run_weighted_experiment`, `async_run_weighted_experiment`, `set_dataset_evaluator_weights`, `async_set_dataset_evaluator_weights` |

**Frontend (TypeScript/React)**

| File | Purpose |
|---|---|
| `app/src/components/core/badge/ratingBand.ts` | Shared band → color/label mapping |
| `app/src/components/core/badge/RatingBadge.tsx` | Small inline badge (score % + band color) |
| `app/src/components/core/badge/RatingSummaryCard.tsx` | Large summary banner |
| `app/src/pages/dataset/evaluators/SetDatasetEvaluatorWeightDialog.tsx` | Weight-setting dialog |
| `app/src/pages/dataset/evaluators/DatasetEvaluatorActionMenu.tsx` | "Set Weight" menu entry |
| `app/src/pages/evaluators/DatasetEvaluatorsTable.tsx` | "weight" column |
| `app/src/pages/experiments/ExperimentsTable.tsx` | "rating" column |
| `app/src/pages/experiments/ExperimentDetailsDialog.tsx` | Rating card in experiment detail panel |
| `app/src/pages/experiment/ExperimentCompareTable.tsx` | Rating card at top of Compare view + per-run badge/breakdown |

**Tests**: `tests/unit/db/test_dataset_evaluators_weight.py`,
`tests/unit/server/api/helpers/test_experiment_rating.py`,
`tests/unit/server/api/types/test_Experiment.py` (`TestExperimentRunRating`,
`TestExperimentRating`), `tests/unit/server/api/types/test_Evaluator.py`
(`TestDatasetEvaluatorWeight`), `tests/unit/server/api/mutations/test_evaluator_mutations.py`
(`TestSetDatasetEvaluatorWeight`), `app/src/components/core/badge/__tests__/RatingBadge.test.tsx`.

Run them with `uv run pytest tests/unit/...` and `cd app && pnpm test`
respectively.

---

## Known limitations

- **Band thresholds are fixed** (`ready ≥ 0.8`, `needs_tweaking ≥ 0.5`),
  not configurable per dataset yet. Deliberate scope decision, not an
  oversight — see the design rationale in
  `docs/superpowers/specs/2026-07-29-weighted-experiment-ratings-design.md`
  if you want the full reasoning.
- **No span/trace-level rating** — this is scoped to Datasets →
  Experiments, not raw production traces.
- **Evaluator name matching is exact and case-sensitive** — a custom
  Python evaluator's reported name must match the `DatasetEvaluator.name`
  exactly for its weight to apply.
- Each `DatasetEvaluators` row needs *some* underlying evaluator
  definition to exist (even if it's just a placeholder never actually
  invoked, as in the custom-judges pattern above) — weight can't be set
  on a name with no `DatasetEvaluator` row at all.

---

## Contributing this back upstream

This fork's history starts from a local snapshot (see the repo's first
commit) rather than `Arize-ai/phoenix`'s real commit history, so it isn't
directly rebase-able onto upstream today. If you want to upstream this,
the cleanest path is a fresh branch off a real `Arize-ai/phoenix` clone,
cherry-picking the commits listed under
[Architecture / file map](#architecture--file-map) above.
