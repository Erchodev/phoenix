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
                for weight_row in weight_rows:
                    weights_by_dataset[weight_row.dataset_id][weight_row.name.root] = (
                        weight_row.weight
                    )

            scores_by_run: defaultdict[int, dict[str, Optional[float]]] = defaultdict(dict)
            score_rows = await session.execute(
                select(
                    models.ExperimentRunAnnotation.experiment_run_id,
                    models.ExperimentRunAnnotation.name,
                    models.ExperimentRunAnnotation.score,
                ).where(models.ExperimentRunAnnotation.experiment_run_id.in_(run_ids))
            )
            for score_row in score_rows:
                scores_by_run[score_row.experiment_run_id][score_row.name] = score_row.score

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
