"""add weight to dataset_evaluators

Revision ID: 6c61ccbd1c1d
Revises: c9d0e1f2a3b4
Create Date: 2026-07-29 15:25:16.058291

"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = '6c61ccbd1c1d'
down_revision: Union[str, None] = 'c9d0e1f2a3b4'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    with op.batch_alter_table("dataset_evaluators") as batch_op:
        batch_op.add_column(
            sa.Column("weight", sa.Float(), nullable=True),
        )


def downgrade() -> None:
    with op.batch_alter_table("dataset_evaluators") as batch_op:
        batch_op.drop_column("weight")
