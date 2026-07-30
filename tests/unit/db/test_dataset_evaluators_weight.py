from typing import Optional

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
            name=Identifier(root="rating-weight-test-evaluator"),
            metadata_={},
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
