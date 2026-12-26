from datetime import date, datetime

import pytest

from app.models import Ingredient, InventoryItem, MealPlanEntry, Recipe, RecipeIngredient
from tests.conftest import HOME, OTHER


def seed(db_session, ingredients, on_hand, servings=4):
    """A 4-serving recipe planned once. Rows are (name, quantity, unit); returns the entry id."""
    ids = {}
    for name, _, _ in [*ingredients, *on_hand]:
        if name not in ids:
            row = Ingredient(name=name)
            db_session.add(row)
            db_session.flush()
            ids[name] = row.id
    recipe = Recipe(name="Curry", servings=4, instructions="cook it")
    db_session.add(recipe)
    db_session.flush()
    for name, quantity, unit in ingredients:
        db_session.add(RecipeIngredient(
            recipe_id=recipe.id, ingredient_id=ids[name], quantity=quantity, unit=unit))
    for day, (name, quantity, unit) in enumerate(on_hand, start=1):
        db_session.add(InventoryItem(
            ingredient_id=ids[name], household_id=HOME, quantity=quantity, unit=unit,
            added_date=datetime(2026, 9, day, 12, 30)))
    entry = MealPlanEntry(
        household_id=HOME, week_start=date(2026, 9, 7), recipe_id=recipe.id, servings=servings)
    db_session.add(entry)
    db_session.commit()
    return entry.id


def stock(db_session):
    rows = db_session.query(InventoryItem).all()
    return sorted((r.ingredient_id, r.unit, r.quantity, r.added_date) for r in rows)


def test_cook_subtracts_scaled_amounts_in_the_stock_unit(client, db_session):
    entry_id = seed(db_session, [("chicken", 800, "g")], [("chicken", 2, "lb")], servings=2)

    response = client.post(f"/meal-plan/{entry_id}/cook")

    assert response.status_code == 200
    assert response.json()["entry"]["cooked_at"] is not None
    assert response.json()["check"] == []
    [(_, unit, quantity, _)] = stock(db_session)
    assert unit == "lb"
    assert quantity == pytest.approx(1.118, abs=0.001)


def test_cook_uses_several_rows(client, db_session):
    entry_id = seed(db_session, [("chicken", 800, "g")], [("chicken", 1, "lb"), ("chicken", 500, "g")])
    client.post(f"/meal-plan/{entry_id}/cook")
    # Oldest first: the pound is gone, the rest came out of the grams.
    [(_, unit, quantity, _)] = stock(db_session)
    assert unit == "g"
    assert quantity == pytest.approx(153.6, abs=0.1)


def test_cook_stops_at_zero_and_removes_the_row(client, db_session):
    entry_id = seed(db_session, [("chicken", 800, "g")], [("chicken", 100, "g")])
    assert client.post(f"/meal-plan/{entry_id}/cook").status_code == 200
    assert stock(db_session) == []


def test_uncomparable_stock_is_left_and_reported(client, db_session):
    entry_id = seed(db_session, [("rice", 2, "cup"), ("salt", 1, "tsp")], [("rice", 1, "bag")])
    before = stock(db_session)
    assert client.post(f"/meal-plan/{entry_id}/cook").json()["check"][0]["name"] == "rice"
    assert stock(db_session) == before


def test_nothing_to_check_when_comparable_stock_covered_it(client, db_session):
    entry_id = seed(db_session, [("rice", 2, "cup")], [("rice", 3, "cup"), ("rice", 1, "bag")])
    assert client.post(f"/meal-plan/{entry_id}/cook").json()["check"] == []


def test_only_this_households_stock_is_used(client, db_session):
    entry_id = seed(db_session, [("chicken", 800, "g")], [("chicken", 900, "g")])
    db_session.query(InventoryItem).update({"household_id": OTHER})
    db_session.commit()
    before = stock(db_session)
    client.post(f"/meal-plan/{entry_id}/cook")
    assert stock(db_session) == before


def test_undo_restores_inventory_exactly(client, db_session):
    entry_id = seed(
        db_session,
        [("chicken", 800, "g"), ("milk", 1, "cup")],
        [("chicken", 1, "lb"), ("chicken", 500, "g"), ("milk", 1, "l")],
    )
    before = stock(db_session)
    client.post(f"/meal-plan/{entry_id}/cook")
    assert stock(db_session) != before

    response = client.delete(f"/meal-plan/{entry_id}/cook")

    assert response.status_code == 200
    assert response.json()["cooked_at"] is None
    assert stock(db_session) == before


def test_undo_after_stock_changed(client, db_session):
    entry_id = seed(
        db_session, [("chicken", 200, "g"), ("milk", 200, "ml")], [("chicken", 500, "g"), ("milk", 500, "ml")])
    client.post(f"/meal-plan/{entry_id}/cook")
    chicken, milk = db_session.query(InventoryItem).order_by(InventoryItem.ingredient_id).all()
    db_session.delete(chicken)
    milk.quantity = 50
    db_session.commit()

    assert client.delete(f"/meal-plan/{entry_id}/cook").status_code == 200
    assert [(unit, quantity) for _, unit, quantity, _ in stock(db_session)] == [("g", 200), ("ml", 250)]


def test_cooking_twice_is_409_and_subtracts_once(client, db_session):
    entry_id = seed(db_session, [("chicken", 200, "g")], [("chicken", 500, "g")])
    assert client.post(f"/meal-plan/{entry_id}/cook").status_code == 200
    assert client.post(f"/meal-plan/{entry_id}/cook").status_code == 409
    assert stock(db_session)[0][2] == 300


def test_undo_when_not_cooked_is_409(client, db_session):
    entry_id = seed(db_session, [("chicken", 200, "g")], [("chicken", 500, "g")])
    assert client.delete(f"/meal-plan/{entry_id}/cook").status_code == 409
    assert stock(db_session)[0][2] == 500


def test_unknown_entry_is_404(client):
    assert client.post("/meal-plan/999/cook").status_code == 404
    assert client.delete("/meal-plan/999/cook").status_code == 404


def test_servings_are_locked_while_cooked(client, db_session):
    entry_id = seed(db_session, [("chicken", 200, "g")], [("chicken", 500, "g")])
    client.post(f"/meal-plan/{entry_id}/cook")
    assert client.patch(f"/meal-plan/{entry_id}", json={"servings": 2}).status_code == 409
    assert client.patch(f"/meal-plan/{entry_id}", json={"day": 2}).status_code == 200
    client.delete(f"/meal-plan/{entry_id}/cook")
    assert client.patch(f"/meal-plan/{entry_id}", json={"servings": 2}).status_code == 200


def test_shortfall_within_one_percent_is_not_reported(client, db_session):
    # The grocery list calls 2 lb enough for 910 g, so cooking must not ask about the pack.
    entry_id = seed(db_session, [("chicken", 910, "g")], [("chicken", 2, "lb"), ("chicken", 1, "pack")])
    assert client.post(f"/meal-plan/{entry_id}/cook").json()["check"] == []


def test_leftover_sliver_is_used_up_and_undo_still_restores_it(client, db_session):
    # 2 lb is 907.18 g; the leftover 0.18 g would show as "0 lb".
    entry_id = seed(db_session, [("chicken", 907, "g")], [("chicken", 2, "lb")])
    before = stock(db_session)
    client.post(f"/meal-plan/{entry_id}/cook")
    assert stock(db_session) == []
    client.delete(f"/meal-plan/{entry_id}/cook")
    assert stock(db_session) == before


def test_cook_skips_lines_without_an_amount(client, db_session):
    entry_id = seed(db_session, [("parsley", None, None)], [("parsley", 1, "bunch")])
    before = stock(db_session)
    assert client.post(f"/meal-plan/{entry_id}/cook").json()["check"] == []
    assert stock(db_session) == before


def test_one_row_wanted_by_two_ingredients_is_used_once_and_restored(client, db_session):
    entry_id = seed(
        db_session, [("chicken", 400, "g"), ("chicken breast", 400, "g")], [("chicken breast", 500, "g")])
    before = stock(db_session)
    client.post(f"/meal-plan/{entry_id}/cook")
    assert stock(db_session) == []
    client.delete(f"/meal-plan/{entry_id}/cook")
    assert stock(db_session) == before


def test_ranking_groceries_and_cooking_agree(client, db_session):
    needed = [
        ("fresh coriander leaves", 1, "bunch"), ("chicken breast", 400, "g"), ("red onion", 1, "each"),
        ("chicken stock", 2, "cup"), ("green onion", 2, "each"), ("salt", 1, "tsp"),
    ]
    on_hand = [("cilantro", 1, "bunch"), ("chicken", 400, "g"), ("onion", 1, "each")]
    entry_id = seed(db_session, needed, on_hand)

    recipe_id = db_session.get(MealPlanEntry, entry_id).recipe_id
    missing = client.get(f"/recipes/{recipe_id}").json()["missing"]
    listed = client.get("/grocery-list", params={"week_start": "2026-09-07"}).json()

    assert missing == ["chicken stock", "green onion"]
    assert [line["ingredient_name"] for line in listed["need"]] == missing
    assert [line["ingredient_name"] for line in listed["check"]] == ["salt"]
    client.post(f"/meal-plan/{entry_id}/cook")
    assert stock(db_session) == []


def cook_now(client, db_session, day=2):
    [recipe] = db_session.query(Recipe).all()
    return client.post("/meal-plan/cook", json={"week_start": "2026-09-07", "day": day, "recipe_id": recipe.id})


def test_cook_without_a_plan_and_undo(client, db_session):
    entry_id = seed(db_session, [("chicken", 800, "g")], [("chicken", 1000, "g")])
    client.delete(f"/meal-plan/{entry_id}")
    before = stock(db_session)

    body = cook_now(client, db_session).json()
    assert (body["planned"], body["entry"]["day"], body["entry"]["servings"]) == (False, 2, 4)
    assert stock(db_session)[0][2] == 200

    assert client.delete(f"/meal-plan/{body['entry']['id']}/cook", params={"remove": True}).status_code == 200
    assert stock(db_session) == before
    assert db_session.query(MealPlanEntry).count() == 0


def test_cooking_a_planned_recipe_uses_the_plan(client, db_session):
    entry_id = seed(db_session, [("chicken", 800, "g")], [("chicken", 1000, "g")], servings=2)
    body = cook_now(client, db_session).json()
    assert (body["planned"], body["entry"]["id"]) == (True, entry_id)
    assert stock(db_session)[0][2] == 600
    # Cooking it once more is a second meal.
    assert cook_now(client, db_session).json()["planned"] is False
    assert db_session.query(MealPlanEntry).count() == 2


def test_used_up_comes_back_with_undo(client, db_session):
    entry_id = seed(
        db_session, [("rice", 1, "cup"), ("parsley", None, None), ("milk", 1, "cup")],
        [("rice", None, None), ("parsley", 1, "bunch"), ("milk", 1, "bag"), ("egg", None, None)])
    before = stock(db_session)
    check = client.post(f"/meal-plan/{entry_id}/cook").json()["check"]
    assert [item["name"] for item in check] == ["rice", "milk"]
    for item in check:
        assert client.post(f"/meal-plan/{entry_id}/used-up", json={"item_id": item["item_id"]}).status_code == 204
    assert client.post(f"/meal-plan/{entry_id}/used-up", json={"item_id": check[0]["item_id"]}).status_code == 404
    assert len(stock(db_session)) == 2

    client.delete(f"/meal-plan/{entry_id}/cook")
    assert stock(db_session) == before


def test_nothing_is_used_up_by_a_meal_not_cooked(client, db_session):
    entry_id = seed(db_session, [("rice", 1, "cup")], [("rice", None, None)])
    [item] = db_session.query(InventoryItem).all()
    assert client.post(f"/meal-plan/{entry_id}/used-up", json={"item_id": item.id}).status_code == 409
    assert db_session.query(InventoryItem).count() == 1
