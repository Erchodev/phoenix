"""Self-contained, runnable example of weighted experiment ratings.

No LLM / API key required -- the "task" and "evaluators" below are plain
Python heuristics over a tiny toy dataset, so the whole thing runs offline
in a few seconds. The point is to demonstrate the *pattern* -- custom
evaluators plus a weights dict, one call to `run_weighted_experiment` --
which is identical whether your task/evaluators are heuristics like these
or real LLM calls.

Usage:
    # 1. Have a Phoenix server from this fork running, e.g.:
    #      uv run phoenix serve
    # 2. Then, from the repo root:
    python examples/weighted_experiment_ratings/run_weighted_eval_example.py
"""

from __future__ import annotations

import asyncio

import pandas as pd
from phoenix.client import AsyncClient
from phoenix.client.experiments import async_run_weighted_experiment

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
# topic matters some, conciseness is a weak tiebreaker signal. This is
# the *entire* weight configuration -- run_weighted_experiment below
# handles registering it, no manual GraphQL required.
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


async def main() -> None:
    client = AsyncClient(base_url=PHOENIX_BASE_URL)

    print(f"Creating dataset with {len(DATASET_ROWS)} example(s)...")
    dataset = await client.datasets.create_dataset(
        name="weighted-rating-example",
        dataframe=pd.DataFrame(DATASET_ROWS),
        input_keys=["question", "topic", "expected_keywords"],
    )
    print(f"Dataset created: {dataset.id}")

    print("\nRunning weighted experiment...")
    await async_run_weighted_experiment(
        dataset=dataset,
        task=support_bot_task,
        evaluators=[keyword_coverage, on_topic, conciseness],
        weights=WEIGHTS,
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
