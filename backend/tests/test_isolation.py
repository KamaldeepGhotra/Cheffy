"""One kitchen can never see or change another's things."""

from datetime import date

import pytest
from fastapi.routing import APIRoute
from fastapi.testclient import TestClient

from app.main import app
from app.models import Ingredient, InventoryItem, MealPlanEntry, Recipe, RecipeIngredient, ShoppingItem
from tests.conftest import HOME, OTHER

WEEK = "2026-09-07"
RECIPE = {"name": "Changed", "servings": 2, "ingredients": ["1 egg"], "steps": []}


@pytest.fixture()
def theirs(db_session, two_kitchens):
    """Olive's kitchen: one item, one recipe and one planned meal that uses it."""
    saffron = Ingredient(name="saffron")
    recipe = Recipe(name="Olive's secret", instructions="Stir.", household_id=OTHER)
    recipe.ingredients = [RecipeIngredient(ingredient=saffron, quantity=1, unit="g", raw_text="1 g saffron")]
    item = InventoryItem(ingredient=saffron, household_id=OTHER, quantity=5, unit="g")
    entry = MealPlanEntry(
        household_id=OTHER, week_start=date(2026, 9, 7), recipe=recipe, servings=4, assigned_to_id="olive")
    shopping = ShoppingItem(household_id=OTHER, name="caviar", recipes=[])
    db_session.add_all([recipe, item, entry, shopping])
    db_session.commit()
    return {"item": item.id, "recipe": recipe.id, "entry": entry.id, "shopping": shopping.id}


def everything(db):
    db.expire_all()
    return [
        [{column.name: getattr(row, column.name) for column in model.__table__.columns} for row in db.query(model)]
        for model in (InventoryItem, Recipe, RecipeIngredient, MealPlanEntry, ShoppingItem)
    ]


def routes():
    return [
        (method, route.path) for route in app.routes if isinstance(route, APIRoute) for method in route.methods
        if route.path != "/health"
    ]


def test_every_route_needs_a_token():
    assert len(routes()) > 15
    for method, path in routes():
        url = path.format(**{name: 1 for name in ("item_id", "recipe_id", "entry_id", "code")})
        assert TestClient(app).request(method, url).status_code == 401, (method, path)


def test_no_route_takes_or_returns_a_household_id():
    for path, methods in app.openapi()["paths"].items():
        for operation in methods.values():
            assert "household_id" not in [p["name"] for p in operation.get("parameters", [])], path
    for name, schema in app.openapi()["components"]["schemas"].items():
        assert "household_id" not in schema.get("properties", {}), name


CALLS = [
    ("PATCH", "/inventory/{item}", {"quantity": 1}),
    ("DELETE", "/inventory/{item}", None),
    ("GET", "/recipes/{recipe}", None),
    ("PATCH", "/recipes/{recipe}", RECIPE),
    ("DELETE", "/recipes/{recipe}", None),
    ("PATCH", "/meal-plan/{entry}", {"day": 2}),
    ("DELETE", "/meal-plan/{entry}", None),
    ("POST", "/meal-plan/{entry}/cook", None),
    ("DELETE", "/meal-plan/{entry}/cook", None),
    ("POST", "/meal-plan/{entry}/used-up", {"item_id": 1}),
    ("POST", "/shopping/recipes/{recipe}", None),
    ("DELETE", "/shopping/{shopping}", None),
]


@pytest.mark.parametrize(("method", "path", "body"), CALLS)
def test_another_kitchens_row_is_404_and_untouched(client, db_session, theirs, method, path, body):
    before = everything(db_session)
    response = client.request(method, path.format(**theirs), json=body)
    assert response.status_code == 404
    assert everything(db_session) == before


def test_every_route_with_an_id_is_covered_above():
    covered = {
        (method, path.format(item="{item_id}", recipe="{recipe_id}", entry="{entry_id}", shopping="{item_id}")) for method, path, _ in CALLS}
    # An invite code isn't an id: holding one is what lets you see that kitchen's name.
    assert {(m, p) for m, p in routes() if "{" in p and "{code}" not in p} == covered


def test_planning_another_kitchens_recipe_is_404(client, theirs):
    response = client.post("/meal-plan", json={"week_start": WEEK, "recipe_id": theirs["recipe"], "servings": 1})
    assert response.status_code == 404


def test_cooking_another_kitchens_recipe_is_404(client, db_session, theirs):
    before = everything(db_session)
    assert client.post("/meal-plan/cook", json={"week_start": WEEK, "day": 1, "recipe_id": theirs["recipe"]}).status_code == 404
    assert everything(db_session) == before


def test_using_up_another_kitchens_item_is_404(client, db_session, theirs):
    recipe = client.post("/recipes", json=RECIPE).json()["id"]
    mine = client.post("/meal-plan/cook", json={"week_start": WEEK, "day": 1, "recipe_id": recipe}).json()["entry"]["id"]
    before = everything(db_session)
    assert client.post(f"/meal-plan/{mine}/used-up", json={"item_id": theirs["item"]}).status_code == 404
    assert everything(db_session) == before


def test_buying_and_undoing_never_touch_another_kitchen(client, db_session, theirs):
    before = everything(db_session)
    assert client.post("/shopping/buy", json={"item_id": theirs["shopping"]}).status_code == 404
    undo = {"line": None, "grocery_id": theirs["item"], "added": 5, "was": "new"}
    assert client.post("/shopping/undo", json=undo).status_code == 404
    assert everything(db_session) == before


def test_lists_never_include_another_kitchens_things(client, other_client, theirs):
    assert client.get("/inventory").json() == []
    assert client.get("/meal-plan", params={"week_start": WEEK}).json() == []
    assert client.get("/shopping", params={"today": WEEK}).json() == {"items": [], "plan": []}
    assert client.get("/recipes").json() == {"results": [], "total": 0}
    assert client.get("/recipes", params={"q": "secret"}).json()["total"] == 0
    nothing = {"results": [], "total": 0}
    assert client.get("/recipes/home").json() == {
        "for_you": nothing, "shop": nothing, "different": nothing, "more": nothing,
        "starter": [], "mine": [], "tastes_chosen": False}
    assert client.get("/ingredients/search", params={"q": "saffron"}).json() == []
    assert client.get("/me").json()["kitchen"]["has_items"] is False
    # The same questions do find things for the person they belong to.
    assert other_client.get("/recipes").json()["total"] == 1
    assert other_client.get("/me").json()["kitchen"]["has_items"] is True


def test_naming_another_kitchen_in_the_request_changes_nothing(client, theirs):
    assert client.get("/inventory", params={"household_id": OTHER}).json() == []
    client.post("/inventory", json={"household_id": OTHER, "ingredient_name": "egg", "quantity": 1, "unit": "each"})
    assert len(client.get("/inventory").json()) == 1


def test_meals_are_only_assigned_to_members(client, db_session, theirs):
    library = Recipe(name="Shared", instructions="x")
    db_session.add(library)
    db_session.commit()
    meal = {"week_start": WEEK, "recipe_id": library.id}
    for stranger in ("olive", "nobody", ""):
        assert client.post("/meal-plan", json={**meal, "assigned_to_id": stranger}).status_code == 422
    created = client.post("/meal-plan", json={**meal, "assigned_to_id": "sam"}).json()
    assert (created["assigned_to_id"], created["assigned_to_name"]) == ("sam", "Sam")
    assert client.patch(f"/meal-plan/{created['id']}", json={"assigned_to_id": "olive"}).status_code == 422
    cleared = client.patch(f"/meal-plan/{created['id']}", json={"assigned_to_id": None}).json()
    assert (cleared["assigned_to_id"], cleared["assigned_to_name"]) == (None, None)
