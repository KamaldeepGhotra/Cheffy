import os
import sqlite3
import subprocess
import sys
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[1]


def alembic(db_path, *args):
    result = subprocess.run(
        [sys.executable, "-m", "alembic", *args],
        cwd=BACKEND,
        env={**os.environ, "DATABASE_URL": f"sqlite:///{db_path}"},
        capture_output=True,
        text=True,
    )
    assert result.returncode == 0, result.stdout + result.stderr


def test_upgrade_from_empty_matches_models(tmp_path):
    db_path = tmp_path / "new.db"
    alembic(db_path, "upgrade", "head")
    # Fails when the models have changes no migration covers.
    alembic(db_path, "check")


def test_existing_database_keeps_its_data(tmp_path):
    db_path = tmp_path / "old.db"
    alembic(db_path, "upgrade", "0001")
    db = sqlite3.connect(db_path)
    db.executescript("""
        INSERT INTO ingredients (id, name) VALUES (1, 'rice');
        INSERT INTO recipes (id, name, servings, instructions, source) VALUES (7, 'Rice bowl', 4, 'cook it', 'ai_generated');
        INSERT INTO recipe_ingredients (recipe_id, ingredient_id, quantity, unit) VALUES (7, 1, 1.5, 'cup'), (7, 1, 2, 'each');
        INSERT INTO inventory_items (ingredient_id, household_id, quantity, unit) VALUES (1, 'roommates', 3, 'cup');
        INSERT INTO meal_plan_entries (household_id, week_start, recipe_id, servings) VALUES ('roommates', '2026-12-21', 7, 4);
        DROP TABLE alembic_version;
    """)
    db.commit()
    db.close()

    # A database made before Alembic: mark it as 0001, then upgrade.
    alembic(db_path, "stamp", "0001")
    alembic(db_path, "upgrade", "head")

    db = sqlite3.connect(db_path)
    [(kitchen,)] = db.execute("SELECT id FROM households").fetchall()
    assert db.execute("SELECT id, name, servings, household_id, kind, hidden, servings_estimated FROM recipes").fetchall() == [
        (7, "Rice bowl", 4, kitchen, "meal", 0, 0)
    ]
    assert db.execute("SELECT raw_text, quantity, position FROM recipe_ingredients ORDER BY id").fetchall() == [
        ("1.5 cup rice", 1.5, 0), ("2 rice", 2, 1)
    ]
    assert db.execute("SELECT quantity FROM inventory_items").fetchall() == [(3,)]
    assert db.execute("SELECT recipe_id FROM meal_plan_entries").fetchall() == [(7,)]


# Two kitchens, a library recipe, one kitchen's edited copy of it, and a cooked and an uncooked meal.
BEFORE_ACCOUNTS = """
    INSERT INTO ingredients (id, name) VALUES (1, 'rice');
    INSERT INTO recipes (id, name, servings, instructions, source, household_id, library_key, copied_from_id) VALUES
        (1, 'Library rice', 4, 'x', 'library', NULL, 'k1', NULL),
        (2, 'My rice', 4, 'x', 'kitchen', 'roommates', NULL, 1),
        (3, 'Their rice', 4, 'x', 'kitchen', 'flat-3', NULL, NULL);
    INSERT INTO recipe_ingredients (recipe_id, ingredient_id, quantity, unit) VALUES (2, 1, 1, 'cup');
    INSERT INTO inventory_items (id, ingredient_id, household_id, quantity, unit) VALUES
        (1, 1, 'roommates', 3, 'cup'), (2, 1, 'flat-3', 5, 'cup');
    INSERT INTO meal_plan_entries
        (id, household_id, week_start, day, recipe_id, servings, assigned_to, cooked_at, cooked_deductions) VALUES
        (1, 'roommates', '2026-12-21', 2, 2, 4, 'Kam', '2026-12-22 18:00:00', '[{"ingredient_id": 1, "quantity": 2}]'),
        (2, 'flat-3', '2026-12-21', NULL, 1, 2, NULL, NULL, NULL);
"""


def check_accounts_migration(rows):
    """`rows` runs a query. Shared with the Postgres tests."""
    kitchens = rows("SELECT id, name, invite_code, is_demo FROM households ORDER BY id")
    assert [(name, bool(demo), len(code)) for _, name, code, demo in kitchens] == [("Our kitchen", False, 6)] * 2
    assert kitchens[0][2] != kitchens[1][2]
    [(mine,)] = rows("SELECT household_id FROM inventory_items WHERE id = 1")
    [(theirs,)] = rows("SELECT household_id FROM inventory_items WHERE id = 2")
    assert {mine, theirs} == {row[0] for row in kitchens}
    assert rows("SELECT id, name, household_id, copied_from_id, library_key FROM recipes ORDER BY id") == [
        (1, "Library rice", None, None, "k1"), (2, "My rice", mine, 1, None), (3, "Their rice", theirs, None, None)]
    assert rows("SELECT id, quantity, unit FROM inventory_items ORDER BY id") == [(1, 3, "cup"), (2, 5, "cup")]
    assert rows("SELECT recipe_id, ingredient_id, quantity, unit FROM recipe_ingredients") == [(2, 1, 1, "cup")]
    assert rows("SELECT id, household_id, day, recipe_id, servings, assigned_to_id FROM meal_plan_entries ORDER BY id") == [
        (1, mine, 2, 2, 4, None), (2, theirs, None, 1, 2, None)]
    [(cooked,)] = rows("SELECT CAST(cooked_deductions AS TEXT) FROM meal_plan_entries WHERE cooked_at IS NOT NULL")
    assert cooked == '[{"ingredient_id": 1, "quantity": 2}]'


def test_accounts_migration_keeps_everything(tmp_path):
    db_path = tmp_path / "old.db"
    alembic(db_path, "upgrade", "0002")
    db = sqlite3.connect(db_path)
    db.executescript(BEFORE_ACCOUNTS)
    db.close()
    alembic(db_path, "upgrade", "head")
    alembic(db_path, "check")
    db = sqlite3.connect(db_path)
    check_accounts_migration(lambda query: db.execute(query).fetchall())
    assert db.execute("PRAGMA foreign_key_check").fetchall() == []


def test_groceries_migration_keeps_amounts(tmp_path):
    db_path = tmp_path / "old.db"
    alembic(db_path, "upgrade", "0002")
    db = sqlite3.connect(db_path)
    db.executescript(BEFORE_ACCOUNTS)
    db.close()
    alembic(db_path, "upgrade", "0003")
    db = sqlite3.connect(db_path)
    before = db.execute("SELECT * FROM inventory_items ORDER BY id").fetchall()
    db.close()
    alembic(db_path, "upgrade", "head")
    db = sqlite3.connect(db_path)
    assert db.execute("SELECT * FROM inventory_items ORDER BY id").fetchall() == before
    assert db.execute("SELECT DISTINCT basics FROM households").fetchall() == [(None,)]


def test_empty_database_gets_no_kitchens(tmp_path):
    db_path = tmp_path / "new.db"
    alembic(db_path, "upgrade", "head")
    assert sqlite3.connect(db_path).execute("SELECT count(*) FROM households").fetchone() == (0,)
