"""optional amounts and basics per kitchen

Revision ID: 0004
Revises: 0003

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = '0004'
down_revision: Union[str, None] = '0003'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column('households', sa.Column('basics', sa.JSON(), nullable=True))
    with op.batch_alter_table('inventory_items') as batch_op:
        batch_op.alter_column('quantity', existing_type=sa.Float(), nullable=True)
        batch_op.alter_column('unit', existing_type=sa.String(), nullable=True)


def downgrade() -> None:
    raise NotImplementedError("Restore the backup instead")
