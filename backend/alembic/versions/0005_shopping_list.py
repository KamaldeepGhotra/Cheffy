"""shopping list

Revision ID: 0005
Revises: 0004

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = '0005'
down_revision: Union[str, None] = '0004'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        'shopping_items',
        sa.Column('id', sa.Integer(), primary_key=True),
        sa.Column('household_id', sa.Integer(), sa.ForeignKey('households.id'), nullable=False),
        sa.Column('name', sa.String(), nullable=False),
        sa.Column('quantity', sa.Float(), nullable=True),
        sa.Column('unit', sa.String(), nullable=True),
        sa.Column('recipes', sa.JSON(), nullable=False),
    )
    op.create_index('ix_shopping_items_household_id', 'shopping_items', ['household_id'])
    # As in 0003: the browser holds a Supabase key, so no table may be readable with it.
    if op.get_bind().dialect.name == 'postgresql':
        op.execute('ALTER TABLE shopping_items ENABLE ROW LEVEL SECURITY')


def downgrade() -> None:
    raise NotImplementedError("Restore the backup instead")
