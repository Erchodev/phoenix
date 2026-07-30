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
                experiment_row.id: experiment_row.dataset_id for experiment_row in experiment_rows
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
                for weight_row in weight_rows:
                    weights_by_dataset[weight_row.dataset_id][weight_row.name.root] = (
                        weight_row.weight
                    )

            run_rows = await session.execute(
                select(models.ExperimentRun.id, models.ExperimentRun.experiment_id).where(
                    models.ExperimentRun.experiment_id.in_(experiment_ids)
                )
            )
            run_ids_by_experiment: defaultdict[int, list[int]] = defaultdict(list)
            all_run_ids: list[int] = []
            for run_row in run_rows:
                run_ids_by_experiment[run_row.experiment_id].append(run_row.id)
                all_run_ids.append(run_row.id)

            scores_by_run: defaultdict[int, dict[str, Optional[float]]] = defaultdict(dict)
            if all_run_ids:
                score_rows = await session.execute(
                    select(
                        models.ExperimentRunAnnotation.experiment_run_id,
                        models.ExperimentRunAnnotation.name,
                        models.ExperimentRunAnnotation.score,
                    ).where(models.ExperimentRunAnnotation.experiment_run_id.in_(all_run_ids))
                )
                for score_row in score_rows:
                    scores_by_run[score_row.experiment_run_id][score_row.name] = score_row.score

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
