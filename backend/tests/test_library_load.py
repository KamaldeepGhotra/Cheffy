import gzip
import json
from datetime import date

import pytest

from app.library.load import DEFAULT, REWRITES, apply_rewrite, load_library, read_rewrites
from app.units import normalize_unit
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
    def run(records, rewrites=None):
        path = tmp_path / "library.json.gz"
        path.write_bytes(gzip.compress(json.dumps(records).encode()))
        ours = tmp_path / "rewrites.txt"
        ours.write_text(rewrites or "")
        return load_library(db_session, path, ours)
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
    db_session.add(MealPlanEntry(household_id=1, week_start=date(2026, 9, 7), recipe_id=dropped.id, servings=2))
    db_session.commit()
    assert load([record("a")]).hidden == 1
    assert dropped.hidden and db_session.query(MealPlanEntry).one().recipe.name == "Soup"
    assert load([record("a")]).hidden == 0
    load([record("a"), record("b")])
    assert not dropped.hidden


def test_kitchen_recipes_are_left_alone(load, db_session):
    db_session.add(Recipe(name="Mine", instructions="x", household_id=1))
    db_session.commit()
    load([record("a")])
    mine = db_session.query(Recipe).filter_by(name="Mine").one()
    assert (mine.household_id, mine.hidden) == (1, False)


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


REWRITE = """
@a | 45 | Onion soup.
!2 onions => 3 onions | 3 | each
!salt => -
!+1 tsp dried thyme | 1 | tsp | dried thyme
Chop the onions.
Simmer with the thyme for 30 minutes.
"""


def test_rewrite_replaces_steps_and_adds_seasoning(load, db_session):
    load([record("a"), record("b")], REWRITE)
    recipe, other = db_session.query(Recipe).order_by(Recipe.library_key)
    assert (recipe.minutes, recipe.instructions) == (45, "Chop the onions.\nSimmer with the thyme for 30 minutes.")
    assert [(ri.raw_text, ri.ingredient.name, ri.quantity, ri.unit) for ri in recipe.ingredients] == [
        ("3 onions", "onion", 3, "each"), ("1 tsp dried thyme", "dried thyme", 1, "tsp")]
    assert recipe.calories is None  # worked out from the old amounts
    assert (other.minutes, other.instructions, other.calories) == (30, "Chop.\nBoil.", 100)


def test_rewrite_of_a_line_that_is_not_there_fails(load):
    with pytest.raises(ValueError, match="2 leeks"):
        load([record("a")], "@a | 45 | Soup.\n!2 leeks => -\nBoil.")


def test_shipped_rewrites_fit_the_library():
    records = {r["key"]: r for r in json.loads(gzip.decompress(DEFAULT.read_bytes()))}
    for key, rewrite in read_rewrites(REWRITES.read_text(encoding="utf-8")).items():
        recipe = apply_rewrite(records[key], rewrite)
        assert recipe["steps"] and recipe["ingredients"] and recipe["minutes"] > 0, key
        for raw, name, quantity, unit in rewrite["added"]:
            assert normalize_unit(unit) == unit, (key, raw)


def test_a_teaspoon_of_a_herb_is_dried(load, db_session):
    load([record("a", ingredients=[
        ("1 tsp oregano", "oregano", 1, "tsp"), ("1 tsp fresh thyme", "thyme", 1, "tsp"), ("1 cup basil", "basil", 1, "cup")])])
    assert [ri.ingredient.name for ri in db_session.query(Recipe).one().ingredients] == ["dried oregano", "thyme", "basil"]
