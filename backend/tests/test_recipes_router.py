from datetime import date

import pytest
from fastapi.testclient import TestClient

from app.db import get_db
from app.main import app
from app.models import Ingredient, InventoryItem, MealPlanEntry, Recipe, RecipeIngredient


@pytest.fixture()
def client(db_session):
    app.dependency_overrides[get_db] = lambda: db_session
    yield TestClient(app)
    app.dependency_overrides.clear()


def ingredient(db_session, name):
    row = db_session.query(Ingredient).filter_by(name=name).first()
    if row is None:
        row = Ingredient(name=name)
        db_session.add(row)
        db_session.flush()
    return row


def add_recipe(db_session, name, needs, household_id=None, **fields):
    recipe = Recipe(name=name, instructions="Chop.\nCook.", household_id=household_id, **fields)
    recipe.ingredients = [
        RecipeIngredient(ingredient=ingredient(db_session, need), quantity=1, unit="each", raw_text=f"1 {need}", position=i)
        for i, need in enumerate(needs)
    ]
    db_session.add(recipe)
    db_session.commit()
    return recipe


def stock(db_session, *names, household_id="roommates"):
    for name in names:
        db_session.add(InventoryItem(ingredient=ingredient(db_session, name), household_id=household_id, quantity=1, unit="each"))
    db_session.commit()


def home(client):
    return client.get("/recipes/home", params={"household_id": "roommates"}).json()


def search(client, **params):
    return client.get("/recipes", params={"household_id": "roommates", **params}).json()


def names(cards):
    return [card["name"] for card in cards]


def test_home_splits_by_what_is_missing(client, db_session):
    stock(db_session, "chicken breast", "rice")
    add_recipe(db_session, "Chicken rice", ["chicken", "rice", "salt", "olive oil"])
    add_recipe(db_session, "Chicken soup", ["chicken", "carrot", "celery", "leek"])
    add_recipe(db_session, "Chicken feast", ["chicken", "carrot", "celery", "leek", "potato"])
    add_recipe(db_session, "Beef stew", ["beef"])
    add_recipe(db_session, "Salted water", ["salt", "water"])
    add_recipe(db_session, "Rice pudding", ["rice"], kind="dessert")

    body = home(client)

    assert names(body["cook_now"]) == ["Chicken rice"]
    assert body["cook_now"][0]["missing"] == []
    assert body["cook_now"][0]["uses"] == 2
    assert names(body["small_shop"]) == ["Chicken soup"]
    assert body["small_shop"][0]["missing"] == ["carrot", "celery", "leek"]
    assert (body["starter"], body["mine"]) == ([], [])


def test_home_puts_fewest_missing_then_most_used_first(client, db_session):
    stock(db_session, "egg", "potato", "cheddar")
    add_recipe(db_session, "Two missing", ["egg", "potato", "cheddar", "leek", "ham"])
    add_recipe(db_session, "One missing, one used", ["egg", "leek"])
    add_recipe(db_session, "One missing, two used", ["egg", "potato", "leek"])
    assert names(home(client)["small_shop"]) == ["One missing, two used", "One missing, one used", "Two missing"]


def test_home_for_an_empty_kitchen(client, db_session):
    add_recipe(db_session, "Quick stew", ["beef"], minutes=30)
    add_recipe(db_session, "Mine", ["egg"], household_id="roommates")
    body = home(client)
    assert names(body["starter"]) == ["Quick stew"]
    assert names(body["mine"]) == ["Mine"]
    assert (body["cook_now"], body["small_shop"]) == ([], [])


def test_only_this_kitchens_recipes_and_stock_count(client, db_session):
    stock(db_session, "egg", household_id="other")
    stock(db_session, "rice")
    add_recipe(db_session, "Theirs", ["rice"], household_id="other")
    add_recipe(db_session, "Mine", ["rice"], household_id="roommates")
    add_recipe(db_session, "Eggs", ["egg"])
    add_recipe(db_session, "Gone", ["rice"], hidden=True)
    body = home(client)
    assert names(body["cook_now"]) == ["Mine"]
    assert body["cook_now"][0]["mine"] is True
    assert body["small_shop"] == []
    assert names(search(client)["results"]) == ["Mine", "Eggs"]


def test_own_version_replaces_the_library_one(client, db_session):
    original = add_recipe(db_session, "Original", ["rice"])
    add_recipe(db_session, "My version", ["rice"], household_id="roommates", copied_from_id=original.id)
    assert names(search(client)["results"]) == ["My version"]
    assert names(client.get("/recipes", params={"household_id": "other"}).json()["results"]) == ["Original"]


def test_search_matches_titles_before_ingredients(client, db_session):
    add_recipe(db_session, "Spring salad", ["green onion", "tomato"])
    add_recipe(db_session, "Tomato soup", ["tomato", "cream"])
    add_recipe(db_session, "Tomato tart", ["tomato"], kind="dessert")
    add_recipe(db_session, "Plain rice", ["rice"])
    assert set(names(search(client, q="tomatoes")["results"][:2])) == {"Tomato soup", "Tomato tart"}
    assert names(search(client, q="tomato")["results"])[2] == "Spring salad"
    # Every word has to be there, typing may be unfinished, and other names count.
    assert names(search(client, q="tomato and cream")["results"]) == ["Tomato soup"]
    assert names(search(client, q="toma sou")["results"]) == ["Tomato soup"]
    assert names(search(client, q="scallions")["results"]) == ["Spring salad"]
    assert search(client, q="zzz") == {"results": [], "total": 0}


def test_filters_leave_out_unknown_values(client, db_session):
    add_recipe(db_session, "Fast lean", ["rice"], minutes=30, calories=400, protein=25)
    add_recipe(db_session, "Slow rich", ["rice"], minutes=31, calories=501, protein=24.9)
    add_recipe(db_session, "Unknown", ["rice"])
    add_recipe(db_session, "Fast cake", ["egg"], kind="dessert", minutes=10)
    assert names(search(client, max_minutes=30, kind="meal")["results"]) == ["Fast lean"]
    assert names(search(client, nutrition="high_protein")["results"]) == ["Fast lean"]
    assert names(search(client, nutrition="lower_calorie")["results"]) == ["Fast lean"]
    assert names(search(client, kind="dessert")["results"]) == ["Fast cake"]
    assert client.get("/recipes", params={"nutrition": "healthy"}).status_code == 422


def test_search_pages(client, db_session):
    for number in range(30):
        add_recipe(db_session, f"Rice {number:02}", ["rice"])
    first, second = search(client, q="rice"), search(client, q="rice", page=2)
    assert (len(first["results"]), len(second["results"]), first["total"]) == (24, 6, 30)
    assert not set(names(first["results"])) & set(names(second["results"]))


def test_recipe_details(client, db_session):
    stock(db_session, "chicken thigh", "scallions")
    recipe = add_recipe(
        db_session, "Stir fry", ["chicken breast", "green onion", "salt"], minutes=20, calories=300,
        source_name="Wikibooks", source_url="https://en.wikibooks.org/wiki/Cookbook:Stir_Fry", servings_estimated=True)
    recipe.ingredients[1].quantity = recipe.ingredients[1].unit = None
    db_session.commit()

    body = client.get(f"/recipes/{recipe.id}", params={"household_id": "roommates"}).json()

    assert body["steps"] == ["Chop.", "Cook."]
    assert body["missing"] == ["chicken breast"]
    assert (body["source_name"], body["servings_estimated"], body["minutes"], body["mine"]) == ("Wikibooks", True, 20, False)
    chicken, onion, salt = body["ingredients"]
    assert (chicken["status"], chicken["related"], chicken["raw_text"]) == ("missing", ["chicken thigh"], "1 chicken breast")
    assert (onion["status"], onion["quantity"], onion["unit"]) == ("have", None, None)
    assert salt["status"] == "staple"


def test_details_of_another_kitchens_recipe_are_404(client, db_session):
    recipe = add_recipe(db_session, "Theirs", ["rice"], household_id="other")
    params = {"household_id": "roommates"}
    assert client.get(f"/recipes/{recipe.id}", params=params).status_code == 404
    assert client.delete(f"/recipes/{recipe.id}", params=params).status_code == 404
    assert client.get("/recipes/999", params=params).status_code == 404
    planned = client.post("/meal-plan", json={
        "household_id": "roommates", "week_start": "2026-09-07", "recipe_id": recipe.id, "servings": 1})
    assert planned.status_code == 404


def test_hidden_recipe_still_opens_from_the_plan(client, db_session):
    recipe = add_recipe(db_session, "Gone", ["rice"], hidden=True)
    assert client.get(f"/recipes/{recipe.id}", params={"household_id": "roommates"}).status_code == 200


def test_delete(client, db_session):
    params = {"household_id": "roommates"}
    library = add_recipe(db_session, "Library", ["rice"])
    mine = add_recipe(db_session, "Mine", ["rice"], household_id="roommates")
    entry = MealPlanEntry(household_id="roommates", week_start=date(2026, 9, 7), recipe_id=mine.id, servings=1)
    db_session.add(entry)
    db_session.commit()

    assert client.delete(f"/recipes/{library.id}", params=params).status_code == 403
    refused = client.delete(f"/recipes/{mine.id}", params=params)
    assert refused.status_code == 409
    assert "2026-09-07" in refused.json()["detail"]
    db_session.delete(entry)
    db_session.commit()
    assert client.delete(f"/recipes/{mine.id}", params=params).status_code == 204
    assert names(search(client)["results"]) == ["Library"]
    assert db_session.query(RecipeIngredient).count() == 1
