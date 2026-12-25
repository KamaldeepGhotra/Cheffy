from sqlalchemy import text

from tests.postgres.conftest import alembic
from tests.test_migrations import BEFORE_ACCOUNTS, check_accounts_migration


def unprotected(engine):
    with engine.connect() as db:
        return db.execute(text(
            "SELECT relname FROM pg_class JOIN pg_namespace n ON n.oid = relnamespace "
            "WHERE n.nspname = 'public' AND relkind = 'r' AND NOT relrowsecurity")).scalars().all()


def test_new_database(empty_database):
    alembic("upgrade", "head")
    alembic("check")
    assert unprotected(empty_database) == []


def test_accounts_migration_keeps_everything(empty_database):
    alembic("upgrade", "0002")
    with empty_database.begin() as db:
        db.exec_driver_sql(BEFORE_ACCOUNTS)
    alembic("upgrade", "head")
    alembic("check")
    assert unprotected(empty_database) == []
    with empty_database.connect() as db:
        check_accounts_migration(lambda query: [tuple(row) for row in db.execute(text(query))])
