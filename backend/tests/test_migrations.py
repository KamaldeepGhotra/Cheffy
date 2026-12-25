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
    assert db.execute("SELECT id, name, servings, household_id, kind, hidden, servings_estimated FROM recipes").fetchall() == [
        (7, "Rice bowl", 4, "roommates", "meal", 0, 0)
    ]
    assert db.execute("SELECT raw_text, quantity, position FROM recipe_ingredients ORDER BY id").fetchall() == [
        ("1.5 cup rice", 1.5, 0), ("2 rice", 2, 1)
    ]
    assert db.execute("SELECT quantity FROM inventory_items").fetchall() == [(3,)]
    assert db.execute("SELECT recipe_id FROM meal_plan_entries").fetchall() == [(7,)]
