"""One-call ergonomics on top of weighted evaluator ratings.

Setting a `DatasetEvaluator`'s weight is a GraphQL-only operation (see
`setDatasetEvaluatorWeight` in the server schema) with no REST endpoint,
so using it from a script means hand-writing GraphQL requests -- creating
a placeholder `DatasetEvaluator` per named indicator if one doesn't
already exist, then setting its weight, before ever calling
`run_experiment`. `set_dataset_evaluator_weights` /
`async_set_dataset_evaluator_weights` do exactly that in one call, and
`run_weighted_experiment` / `async_run_weighted_experiment` fold it
directly into the existing `run_experiment` / `async_run_experiment`
entry points so a weighted experiment is no more code than an
unweighted one -- see `examples/weighted_experiment_ratings/` in the
Phoenix repo for a complete, runnable example.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any, Mapping, Optional

if TYPE_CHECKING:
    from phoenix.client.client import AsyncClient, Client

# run_experiment / async_run_experiment are imported lazily, inside the
# functions below, rather than at module level: they live in
# phoenix.client.experiments's own __init__.py, which imports this module
# to re-export run_weighted_experiment -- a module-level import here
# would be circular.
from phoenix.client.resources.datasets import Dataset
from phoenix.client.resources.experiments.types import (
    ExperimentEvaluators,
    ExperimentTask,
    RanExperiment,
)

_LIST_BUILTIN_EVALUATORS_QUERY = "{ builtInEvaluators { id } }"

_LIST_DATASET_EVALUATORS_QUERY = """
  query($id: ID!) {
    node(id: $id) {
      ... on Dataset { datasetEvaluators { edges { node { id name } } } }
    }
  }
"""

_CREATE_BUILTIN_EVALUATOR_MUTATION = """
  mutation($input: CreateDatasetBuiltinEvaluatorInput!) {
    createDatasetBuiltinEvaluator(input: $input) { evaluator { id } }
  }
"""

_SET_WEIGHT_MUTATION = """
  mutation($input: SetDatasetEvaluatorWeightInput!) {
    setDatasetEvaluatorWeight(input: $input) { evaluator { id name weight } }
  }
"""


def _extract_graphql_data(payload: Mapping[str, Any]) -> Mapping[str, Any]:
    if payload.get("errors"):
        raise RuntimeError(f"Phoenix GraphQL error: {payload['errors']}")
    return payload["data"]


def set_dataset_evaluator_weights(
    *,
    dataset: Dataset,
    weights: Mapping[str, float],
    client: Optional["Client"] = None,
) -> None:
    """Sets the rating weight for each named indicator in `weights` on
    `dataset`, creating a placeholder `DatasetEvaluator` for any name that
    doesn't already have one. Idempotent: safe to call repeatedly (e.g. on
    every run of a script) against the same dataset.

    A weight only needs *some* `DatasetEvaluator` row to attach to for
    `Experiment.rating` / `ExperimentRun.rating` to pick it up -- it does
    not need to be the evaluator that actually produces the score. This
    lets you weight scores coming from your own evaluator functions
    (passed to `run_experiment`/`run_weighted_experiment`) just as easily
    as scores from a Phoenix-native LLM/Code/Built-in evaluator, as long
    as the names match.

    Args:
        dataset: The `Dataset` (as returned by `client.datasets.create_dataset`
            or `client.datasets.get_dataset`) to set weights on.
        weights: Indicator name -> weight. A name with no matching score on
            an example is simply excluded from that example's rating, same
            as an unweighted indicator.
        client: A Phoenix `Client`. Defaults to `Client()` (reads
            `PHOENIX_COLLECTOR_ENDPOINT`/`PHOENIX_API_KEY` from the
            environment the same way `run_experiment` does).
    """
    if client is None:
        from phoenix.client import Client

        client = Client()
    _set_dataset_evaluator_weights_sync(client=client, dataset=dataset, weights=weights)


async def async_set_dataset_evaluator_weights(
    *,
    dataset: Dataset,
    weights: Mapping[str, float],
    client: Optional["AsyncClient"] = None,
) -> None:
    """Async counterpart to `set_dataset_evaluator_weights` -- see there
    for full documentation."""
    if client is None:
        from phoenix.client import AsyncClient

        client = AsyncClient()

    http_client = client._client
    builtins = _extract_graphql_data(
        (
            await http_client.post(url="graphql", json={"query": _LIST_BUILTIN_EVALUATORS_QUERY})
        ).json()
    )["builtInEvaluators"]
    if not builtins:
        raise RuntimeError(
            "No builtin evaluators are synced on this server -- "
            "set_dataset_evaluator_weights needs at least one to use as a "
            "placeholder for any weighted indicator that doesn't already "
            "have a DatasetEvaluator."
        )
    placeholder_id = builtins[0]["id"]

    existing = _extract_graphql_data(
        (
            await http_client.post(
                url="graphql",
                json={"query": _LIST_DATASET_EVALUATORS_QUERY, "variables": {"id": dataset.id}},
            )
        ).json()
    )["node"]["datasetEvaluators"]["edges"]
    existing_by_name = {edge["node"]["name"]: edge["node"]["id"] for edge in existing}

    for name, weight in weights.items():
        dataset_evaluator_id = existing_by_name.get(name)
        if dataset_evaluator_id is None:
            created = _extract_graphql_data(
                (
                    await http_client.post(
                        url="graphql",
                        json={
                            "query": _CREATE_BUILTIN_EVALUATOR_MUTATION,
                            "variables": {
                                "input": {
                                    "datasetId": dataset.id,
                                    "evaluatorId": placeholder_id,
                                    "name": name,
                                    "inputMapping": {"literalMapping": {}, "pathMapping": {}},
                                    "description": (
                                        f"Weight holder for the '{name}' rating indicator, "
                                        "created by set_dataset_evaluator_weights."
                                    ),
                                }
                            },
                        },
                    )
                ).json()
            )
            dataset_evaluator_id = created["createDatasetBuiltinEvaluator"]["evaluator"]["id"]

        (
            await http_client.post(
                url="graphql",
                json={
                    "query": _SET_WEIGHT_MUTATION,
                    "variables": {
                        "input": {"datasetEvaluatorId": dataset_evaluator_id, "weight": weight}
                    },
                },
            )
        ).raise_for_status()


def _set_dataset_evaluator_weights_sync(
    *, client: "Client", dataset: Dataset, weights: Mapping[str, float]
) -> None:
    http_client = client._client
    builtins = _extract_graphql_data(
        http_client.post(url="graphql", json={"query": _LIST_BUILTIN_EVALUATORS_QUERY}).json()
    )["builtInEvaluators"]
    if not builtins:
        raise RuntimeError(
            "No builtin evaluators are synced on this server -- "
            "set_dataset_evaluator_weights needs at least one to use as a "
            "placeholder for any weighted indicator that doesn't already "
            "have a DatasetEvaluator."
        )
    placeholder_id = builtins[0]["id"]

    existing = _extract_graphql_data(
        http_client.post(
            url="graphql",
            json={"query": _LIST_DATASET_EVALUATORS_QUERY, "variables": {"id": dataset.id}},
        ).json()
    )["node"]["datasetEvaluators"]["edges"]
    existing_by_name = {edge["node"]["name"]: edge["node"]["id"] for edge in existing}

    for name, weight in weights.items():
        dataset_evaluator_id = existing_by_name.get(name)
        if dataset_evaluator_id is None:
            created = _extract_graphql_data(
                http_client.post(
                    url="graphql",
                    json={
                        "query": _CREATE_BUILTIN_EVALUATOR_MUTATION,
                        "variables": {
                            "input": {
                                "datasetId": dataset.id,
                                "evaluatorId": placeholder_id,
                                "name": name,
                                "inputMapping": {"literalMapping": {}, "pathMapping": {}},
                                "description": (
                                    f"Weight holder for the '{name}' rating indicator, "
                                    "created by set_dataset_evaluator_weights."
                                ),
                            }
                        },
                    },
                ).json()
            )
            dataset_evaluator_id = created["createDatasetBuiltinEvaluator"]["evaluator"]["id"]

        http_client.post(
            url="graphql",
            json={
                "query": _SET_WEIGHT_MUTATION,
                "variables": {
                    "input": {"datasetEvaluatorId": dataset_evaluator_id, "weight": weight}
                },
            },
        ).raise_for_status()


def run_weighted_experiment(
    *,
    dataset: Dataset,
    task: ExperimentTask,
    evaluators: ExperimentEvaluators,
    weights: Mapping[str, float],
    client: Optional["Client"] = None,
    **kwargs: Any,
) -> RanExperiment:
    """`run_experiment`, plus registering `weights` on `dataset` first so
    the resulting `Experiment.rating` / `ExperimentRun.rating` reflect
    them. Every other argument is forwarded to `run_experiment` unchanged
    -- see its docstring for the full list (`experiment_name`, `dry_run`,
    `repetitions`, etc.).

    Example::

        from phoenix.client.experiments import run_weighted_experiment

        run_weighted_experiment(
            dataset=dataset,
            task=my_task,
            evaluators=[groundedness, correctness, context_relevance],
            weights={"groundedness": 3, "correctness": 3, "context_relevance": 1},
        )
    """
    if client is None:
        from phoenix.client import Client

        client = Client()
    _set_dataset_evaluator_weights_sync(client=client, dataset=dataset, weights=weights)
    from phoenix.client.experiments import run_experiment

    return run_experiment(
        dataset=dataset, task=task, evaluators=evaluators, client=client, **kwargs
    )


async def async_run_weighted_experiment(
    *,
    dataset: Dataset,
    task: ExperimentTask,
    evaluators: ExperimentEvaluators,
    weights: Mapping[str, float],
    client: Optional["AsyncClient"] = None,
    **kwargs: Any,
) -> RanExperiment:
    """Async counterpart to `run_weighted_experiment` -- see there for
    full documentation. Use this one if your `task`/`evaluators` are
    `async def` functions (the sync `run_experiment` cannot run them --
    see its own docstring)."""
    if client is None:
        from phoenix.client import AsyncClient

        client = AsyncClient()
    await async_set_dataset_evaluator_weights(client=client, dataset=dataset, weights=weights)
    from phoenix.client.experiments import async_run_experiment

    return await async_run_experiment(
        dataset=dataset, task=task, evaluators=evaluators, client=client, **kwargs
    )
