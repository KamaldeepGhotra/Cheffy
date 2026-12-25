"""recipe_library

Revision ID: 0002
Revises: 0001
Create Date: 2026-12-25 17:02:28.000866

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = '0002'
down_revision: Union[str, None] = '0001'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    with op.batch_alter_table('recipe_ingredients', schema=None) as batch_op:
        batch_op.add_column(sa.Column('raw_text', sa.String(), server_default='', nullable=False))
        batch_op.add_column(sa.Column('position', sa.Integer(), server_default='0', nullable=False))
        batch_op.alter_column('quantity',
               existing_type=sa.FLOAT(),
               nullable=True)
        batch_op.alter_column('unit',
               existing_type=sa.VARCHAR(),
               nullable=True)
        batch_op.create_index(batch_op.f('ix_recipe_ingredients_recipe_id'), ['recipe_id'], unique=False)

    with op.batch_alter_table('recipes', schema=None) as batch_op:
        batch_op.add_column(sa.Column('household_id', sa.String(), nullable=True))
        batch_op.add_column(sa.Column('source_name', sa.String(), nullable=True))
        batch_op.add_column(sa.Column('source_url', sa.String(), nullable=True))
        batch_op.add_column(sa.Column('kind', sa.String(), server_default='meal', nullable=False))
        batch_op.add_column(sa.Column('minutes', sa.Integer(), nullable=True))
        batch_op.add_column(sa.Column('servings_estimated', sa.Boolean(), server_default=sa.false(), nullable=False))
        batch_op.add_column(sa.Column('hidden', sa.Boolean(), server_default=sa.false(), nullable=False))
        batch_op.add_column(sa.Column('copied_from_id', sa.Integer(), nullable=True))
        batch_op.add_column(sa.Column('library_key', sa.String(), nullable=True))
        batch_op.create_index(batch_op.f('ix_recipes_household_id'), ['household_id'], unique=False)
        batch_op.create_index(batch_op.f('ix_recipes_library_key'), ['library_key'], unique=True)
        batch_op.create_foreign_key('fk_recipes_copied_from_id', 'recipes', ['copied_from_id'], ['id'])

    # Everything here before the library belongs to the one kitchen there was.
    db = op.get_bind()
    db.execute(sa.text("UPDATE recipes SET household_id = 'roommates'"))
    rows = db.execute(sa.text(
        "SELECT ri.id, ri.recipe_id, ri.quantity, ri.unit, i.name FROM recipe_ingredients ri "
        "JOIN ingredients i ON i.id = ri.ingredient_id ORDER BY ri.recipe_id, ri.id"
    )).all()
    position, last_recipe = 0, None
    for row_id, recipe_id, quantity, unit, name in rows:
        position = position + 1 if recipe_id == last_recipe else 0
        last_recipe = recipe_id
        unit = "" if unit == "each" else f"{unit} "
        db.execute(
            sa.text("UPDATE recipe_ingredients SET raw_text = :raw, position = :position WHERE id = :id"),
            {"raw": f"{quantity:g} {unit}{name}", "position": position, "id": row_id},
        )


def downgrade() -> None:
    with op.batch_alter_table('recipes', schema=None) as batch_op:
        batch_op.drop_constraint('fk_recipes_copied_from_id', type_='foreignkey')
        batch_op.drop_index(batch_op.f('ix_recipes_library_key'))
        batch_op.drop_index(batch_op.f('ix_recipes_household_id'))
        batch_op.drop_column('library_key')
        batch_op.drop_column('copied_from_id')
        batch_op.drop_column('hidden')
        batch_op.drop_column('servings_estimated')
        batch_op.drop_column('minutes')
        batch_op.drop_column('kind')
        batch_op.drop_column('source_url')
        batch_op.drop_column('source_name')
        batch_op.drop_column('household_id')

    with op.batch_alter_table('recipe_ingredients', schema=None) as batch_op:
        batch_op.drop_index(batch_op.f('ix_recipe_ingredients_recipe_id'))
        batch_op.alter_column('unit',
               existing_type=sa.VARCHAR(),
               nullable=False)
        batch_op.alter_column('quantity',
               existing_type=sa.FLOAT(),
               nullable=False)
        batch_op.drop_column('position')
        batch_op.drop_column('raw_text')

