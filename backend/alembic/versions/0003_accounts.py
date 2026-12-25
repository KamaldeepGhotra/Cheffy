"""accounts and kitchens

Revision ID: 0003
Revises: 0002

"""
import secrets
from datetime import datetime, timezone
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = '0003'
down_revision: Union[str, None] = '0002'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

OWNED = ('inventory_items', 'meal_plan_entries', 'recipes')
CODE_ALPHABET = 'ABCDEFGHJKMNPQRSTUVWXYZ23456789'


def upgrade() -> None:
    op.create_table(
        'households',
        sa.Column('id', sa.Integer(), primary_key=True),
        sa.Column('name', sa.String(), nullable=False),
        sa.Column('invite_code', sa.String(6), nullable=False, unique=True),
        sa.Column('is_demo', sa.Boolean(), nullable=False),
        sa.Column('created_at', sa.DateTime(), nullable=False),
    )
    op.create_table(
        'profiles',
        sa.Column('id', sa.String(36), primary_key=True),
        sa.Column('display_name', sa.String(), nullable=False),
        sa.Column('household_id', sa.Integer(), sa.ForeignKey('households.id'), nullable=False),
        sa.Column('created_at', sa.DateTime(), nullable=False),
    )
    op.create_index('ix_profiles_household_id', 'profiles', ['household_id'])

    # Kitchens were just a name on each row. Each name becomes a real kitchen, with nobody in it
    # yet: its people sign in and join with its invite code.
    db = op.get_bind()
    names = sorted({
        name for table in OWNED
        for (name,) in db.execute(sa.text(f'SELECT DISTINCT household_id FROM {table} WHERE household_id IS NOT NULL'))
    })
    codes: set[str] = set()
    while len(codes) < len(names):
        codes.add(''.join(secrets.choice(CODE_ALPHABET) for _ in range(6)))
    ids = {}
    for name, code in zip(names, codes):
        ids[name] = db.execute(
            sa.text(
                "INSERT INTO households (name, invite_code, is_demo, created_at) "
                "VALUES ('Our kitchen', :code, :demo, :now) RETURNING id"
            ).bindparams(sa.bindparam('demo', type_=sa.Boolean()), sa.bindparam('now', type_=sa.DateTime())),
            {'code': code, 'demo': False, 'now': datetime.now(timezone.utc).replace(tzinfo=None)},
        ).scalar_one()

    for table in OWNED:
        op.add_column(table, sa.Column('new_household_id', sa.Integer(), nullable=True))
        for name, household_id in ids.items():
            db.execute(
                sa.text(f'UPDATE {table} SET new_household_id = :id WHERE household_id = :name'),
                {'id': household_id, 'name': name})
        with op.batch_alter_table(table) as batch_op:
            batch_op.drop_index(f'ix_{table}_household_id')
            batch_op.drop_column('household_id')
        with op.batch_alter_table(table) as batch_op:
            batch_op.alter_column(
                'new_household_id', new_column_name='household_id',
                existing_type=sa.Integer(), nullable=table == 'recipes')
        with op.batch_alter_table(table) as batch_op:
            batch_op.create_index(f'ix_{table}_household_id', ['household_id'])
            batch_op.create_foreign_key(f'fk_{table}_household_id', 'households', ['household_id'], ['id'])

    # Names can't be matched to accounts nobody has made yet, so old assignments are cleared.
    with op.batch_alter_table('meal_plan_entries') as batch_op:
        batch_op.drop_column('assigned_to')
        batch_op.add_column(sa.Column('assigned_to_id', sa.String(36), nullable=True))
        batch_op.create_foreign_key('fk_meal_plan_entries_assigned_to_id', 'profiles', ['assigned_to_id'], ['id'])

    # The browser holds a Supabase key, so no table may be readable with it. The API connects as
    # the tables' owner, which these rules don't apply to.
    if db.dialect.name == 'postgresql':
        for table in sa.inspect(db).get_table_names():
            op.execute(f'ALTER TABLE "{table}" ENABLE ROW LEVEL SECURITY')


def downgrade() -> None:
    raise NotImplementedError("Restore the backup instead")
