"""Self-contained, runnable example of weighted experiment ratings.

No LLM / API key required -- the "task" and "evaluators" below are plain
Python heuristics over a tiny toy dataset, so the whole thing runs offline
in a few seconds. The point is to demonstrate the *pattern* (weight
registration via GraphQL, custom evaluators passed to run_experiment, and
where the resulting rating shows up), which is identical whether your
task/evaluators are heuristics like these or real LLM calls.

Usage:
    # 1. Have a Phoenix server from this fork running, e.g.:
    #      uv run phoenix serve
    # 2. Then, from the repo root:
    python examples/weighted_experiment_ratings/run_weighted_eval_example.py
"""

from __future__ import annotations

import asyncio

import httpx
import pandas as pd
from phoenix.client import AsyncClient
from phoenix.client.experiments import async_run_experiment

PHOENIX_BASE_URL = "http://localhost:6006/"

# A tiny, fictional knowledge base -- the "app under test" is a support
# bot that answers questions about a made-up product using this lookup.
KNOWLEDGE_BASE = {
    "pricing": "Acme Widget costs $9/month for the Basic plan and $29/month for Pro.",
    "refund": "Acme Widget offers a 30-day money-back guarantee, no questions asked.",
    "support": "Acme Widget support is available via email at support@acme.example.",
}

DATASET_ROWS = [
    {
        "question": "How much does Acme Widget cost?",
        "topic": "pricing",
        "expected_keywords": "9,29,plan",
    },
    {
        "question": "Can I get a refund for Acme Widget?",
        "topic": "refund",
        "expected_keywords": "30-day,guarantee",
    },
    {
        "question": "How do I contact Acme Widget support?",
        "topic": "support",
        "expected_keywords": "email,support@acme.example",
    },
]

# indicator name -> weight. Keyword coverage matters most, staying on
# topic matters some, conciseness is a weak tiebreaker signal.
WEIGHTS = {"keyword_coverage": 3.0, "on_topic": 2.0, "conciseness": 1.0}


def support_bot_task(input: dict) -> dict:
    """The toy "app under test": looks up a canned answer by topic."""
    answer = KNOWLEDGE_BASE.get(input["topic"], "Sorry, I don't know about that.")
    return {"answer": answer}


def keyword_coverage(output: dict, input: dict) -> dict:
    keywords = [k.strip().lower() for k in input["expected_keywords"].split(",")]
    answer = output["answer"].lower()
    hits = sum(1 for k in keywords if k in answer)
    score = hits / len(keywords) if keywords else 0.0
    return {"score": score, "label": f"{hits}/{len(keywords)} keywords"}


def on_topic(output: dict) -> dict:
    score = 1.0 if "acme widget" in output["answer"].lower() else 0.0
    return {"score": score, "label": "on_topic" if score else "off_topic"}


def conciseness(output: dict) -> dict:
    length = len(output["answer"])
    score = 1.0 if length <= 120 else max(0.0, 1.0 - (length - 120) / 120)
    return {"score": round(score, 2), "label": f"{length} chars"}


def _gql(query: str, variables: dict) -> dict:
    resp = httpx.post(
        f"{PHOENIX_BASE_URL}graphql", json={"query": query, "variables": variables}, timeout=30
    )
    resp.raise_for_status()
    payload = resp.json()
    if payload.get("errors"):
        raise RuntimeError(f"GraphQL error: {payload['errors']}")
    return payload["data"]


def register_weighted_indicators(dataset_id: str) -> None:
    """Idempotent: safe to re-run against a dataset that already has these
    registered (e.g. because you ran this example before)."""
    builtins = _gql("{ builtInEvaluators { id name } }", {})["builtInEvaluators"]
    if not builtins:
        raise RuntimeError(
            "No builtin evaluators found on this server -- is it a fresh, empty database?"
        )
    placeholder_id = builtins[0]["id"]

    existing = _gql(
        """
          query($id: ID!) {
            node(id: $id) {
              ... on Dataset { datasetEvaluators { edges { node { id name } } } }
            }
          }
        """,
        {"id": dataset_id},
    )["node"]["datasetEvaluators"]["edges"]
    existing_by_name = {edge["node"]["name"]: edge["node"]["id"] for edge in existing}

    for name, weight in WEIGHTS.items():
        if name in existing_by_name:
            dataset_evaluator_id = existing_by_name[name]
        else:
            created = _gql(
                """
                  mutation($input: CreateDatasetBuiltinEvaluatorInput!) {
                    createDatasetBuiltinEvaluator(input: $input) { evaluator { id } }
                  }
                """,
                {
                    "input": {
                        "datasetId": dataset_id,
                        "evaluatorId": placeholder_id,
                        "name": name,
                        "inputMapping": {"literalMapping": {}, "pathMapping": {}},
                        "description": f"Weight holder for '{name}' (see examples/weighted_experiment_ratings).",
                    }
                },
            )
            dataset_evaluator_id = created["createDatasetBuiltinEvaluator"]["evaluator"]["id"]

        result = _gql(
            """
              mutation($input: SetDatasetEvaluatorWeightInput!) {
                setDatasetEvaluatorWeight(input: $input) { evaluator { name weight } }
              }
            """,
            {"input": {"datasetEvaluatorId": dataset_evaluator_id, "weight": weight}},
        )
        updated = result["setDatasetEvaluatorWeight"]["evaluator"]
        print(f"  weighted indicator: {updated['name']} = {updated['weight']}")


async def main() -> None:
    client = AsyncClient(base_url=PHOENIX_BASE_URL)

    print(f"Creating dataset with {len(DATASET_ROWS)} example(s)...")
    dataset = await client.datasets.create_dataset(
        name="weighted-rating-example",
        dataframe=pd.DataFrame(DATASET_ROWS),
        input_keys=["question", "topic", "expected_keywords"],
    )
    print(f"Dataset created: {dataset.id}")

    print("Registering weighted rating indicators...")
    register_weighted_indicators(dataset.id)

    print("\nRunning experiment...")
    await async_run_experiment(
        dataset=dataset,
        task=support_bot_task,
        evaluators=[keyword_coverage, on_topic, conciseness],
        experiment_name="weighted-rating-example",
        experiment_description="Toy example: weighted rating over heuristic evaluators, no API key required.",
        client=client,
    )
    print(
        f"\nDone. Open {PHOENIX_BASE_URL} and look at the "
        "'weighted-rating-example' dataset's experiment to see the rating."
    )


if __name__ == "__main__":
    asyncio.run(main())
