import gzip
import json
from datetime import date

import pytest

from app.library.load import DEFAULT, load_library
from app.models import Ingredient, MealPlanEntry, Recipe, RecipeIngredient


def record(key, name="Soup", ingredients=(("2 onions", "onion", 2, "each"), ("salt", "salt", None, None))):
    return {
        "key": key, "name": name, "kind": "meal", "source_name": "Wikibooks", "source_url": f"https://x.test/{key}",
        "minutes": 30, "servings": 4, "servings_estimated": True,
        "nutrition": {"calories": 100.0, "protein": 5.0, "fat": 2.0, "carbs": 9.0},
        "steps": ["Chop.", "Boil."], "ingredients": [list(row) for row in ingredients],
    }


@pytest.fixture()
def load(db_session, tmp_path):
    def run(records):
        path = tmp_path / "library.json.gz"
        path.write_bytes(gzip.compress(json.dumps(records).encode()))
        return load_library(db_session, path)
    return run


def test_loads_recipes_for_everyone(load, db_session):
    assert vars(load([record("a"), record("b", "Stew")])) == {"added": 2, "updated": 0, "hidden": 0}
    recipe = db_session.query(Recipe).filter_by(library_key="a").one()
    assert (recipe.household_id, recipe.instructions, recipe.calories, recipe.servings_estimated) == (
        None, "Chop.\nBoil.", 100, True)
    assert [(ri.raw_text, ri.ingredient.name, ri.quantity, ri.unit) for ri in recipe.ingredients] == [
        ("2 onions", "onion", 2, "each"), ("salt", "salt", None, None)]
    assert db_session.query(Ingredient).count() == 2


def test_loading_again_changes_nothing(load, db_session):
    load([record("a")])
    before = [ri.id for ri in db_session.query(RecipeIngredient)]
    assert vars(load([record("a")])) == {"added": 0, "updated": 0, "hidden": 0}
    assert [ri.id for ri in db_session.query(RecipeIngredient)] == before


def test_changed_recipe_keeps_its_id(load, db_session):
    load([record("a")])
    recipe_id = db_session.query(Recipe).one().id
    assert load([record("a", "Better soup", [("1 leek", "leek", 1, "each")])]).updated == 1
    recipe = db_session.query(Recipe).one()
    assert (recipe.id, recipe.name, [ri.ingredient.name for ri in recipe.ingredients]) == (recipe_id, "Better soup", ["leek"])
    assert db_session.query(RecipeIngredient).count() == 1


def test_dropped_recipe_is_hidden_and_can_return(load, db_session):
    load([record("a"), record("b")])
    dropped = db_session.query(Recipe).filter_by(library_key="b").one()
    db_session.add(MealPlanEntry(household_id="h", week_start=date(2026, 9, 7), recipe_id=dropped.id, servings=2))
    db_session.commit()
    assert load([record("a")]).hidden == 1
    assert dropped.hidden and db_session.query(MealPlanEntry).one().recipe.name == "Soup"
    assert load([record("a")]).hidden == 0
    load([record("a"), record("b")])
    assert not dropped.hidden


def test_kitchen_recipes_are_left_alone(load, db_session):
    db_session.add(Recipe(name="Mine", instructions="x", household_id="roommates"))
    db_session.commit()
    load([record("a")])
    mine = db_session.query(Recipe).filter_by(name="Mine").one()
    assert (mine.household_id, mine.hidden) == ("roommates", False)


def test_shipped_file_is_complete():
    records = json.loads(gzip.decompress(DEFAULT.read_bytes()))
    assert 2700 <= len(records) <= 3300
    assert DEFAULT.stat().st_size < 3_000_000
    assert len({r["key"] for r in records}) == len(records)
    for r in records:
        assert r["name"] and r["steps"] and r["ingredients"] and r["servings"] >= 1
        assert r["source_url"].startswith("https://")
        assert r["kind"] in {"meal", "side", "bread", "dessert", "drink"}
        assert not (r["servings_estimated"] and r["nutrition"])
        assert all(raw and name and (quantity is None) == (unit is None) and (quantity is None or quantity > 0)
                   for raw, name, quantity, unit in r["ingredients"]), r["key"]
