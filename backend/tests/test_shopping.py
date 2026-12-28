import pytest

from app.models import Ingredient, InventoryItem
from tests.test_recipes_router import add_recipe, stock
from tests.test_shopping_plan import seed_meal


def add(client, *lines):
    response = client.post("/shopping", json=[
        {"name": name, "quantity": quantity, "unit": unit} for name, quantity, unit in lines])
    assert response.status_code == 200
    return response.json()


def listed(client):
    items = client.get("/shopping", params={"today": "2026-09-07"}).json()["items"]
    return [(item["name"], item["quantity"], item["unit"], item["recipes"]) for item in items]


def planned(client):
    return [line["name"] for line in client.get("/shopping", params={"today": "2026-09-07"}).json()["plan"]]


def groceries(client):
    return sorted((i["ingredient_name"], i["quantity"], i["unit"]) for i in client.get("/inventory").json())


def buy(client, item_id):
    response = client.post("/shopping/buy", json={"item_id": item_id})
    assert response.status_code == 200
    return response.json()


def undo(client, bought):
    assert client.post("/shopping/undo", json=bought).status_code == 204


def test_typing_things(client):
    add(client, ("milk", 1, "liters"), ("Paper towels", None, None))
    add(client, ("Milk", 2, "l"), ("paper towel", 2, "rolls"), ("milk", 1, "bag"))
    assert listed(client) == [("milk", 3, "l", []), ("Paper towels", 2, "rolls", []), ("milk", 1, "bag", [])]
    [first, *_] = client.get("/shopping", params={"today": "2026-09-07"}).json()["items"]
    assert client.delete(f"/shopping/{first['id']}").status_code == 204
    assert client.delete(f"/shopping/{first['id']}").status_code == 404
    assert len(listed(client)) == 2


@pytest.mark.parametrize("line", [{"name": " "}, {"name": "x" * 101}, {"name": "egg", "quantity": 0}])
def test_bad_lines_are_422(client, line):
    assert client.post("/shopping", json=[line]).status_code == 422
    assert client.post("/shopping", json=[]).status_code == 422
    assert listed(client) == []


def test_what_a_recipe_is_missing(client, db_session):
    stock(db_session, "rice")
    soup = add_recipe(db_session, "Soup", ["rice", "leek", "salt", "leek", "carrot"])
    pie = add_recipe(db_session, "Pie", ["fresh leek"])
    for recipe in (soup, pie, soup):
        assert client.post(f"/shopping/recipes/{recipe.id}").status_code == 200
    # Adding the same recipe again changes nothing.
    assert listed(client) == [("leek", 3, "each", ["Soup", "Pie"]), ("carrot", 1, "each", ["Soup"])]


def test_buying_food_moves_it_and_undo_moves_it_back(client, db_session):
    stock(db_session, "egg", "rice")
    db_session.query(InventoryItem).filter(InventoryItem.ingredient.has(name="rice")).update(
        {"quantity": None, "unit": None}, synchronize_session=False)
    db_session.commit()
    add_recipe(db_session, "Any", ["milk", "egg", "rice"])
    before = groceries(client)
    items = add(client, ("milk", None, None), ("eggs", 12, ""), ("rice", 2, "lb"), ("Paper towels", None, None))
    on_list = listed(client)

    bought = [buy(client, item["id"]) for item in items]

    assert listed(client) == []
    assert groceries(client) == [("egg", 13, "each"), ("milk", None, None), ("rice", 2, "lb")]
    assert [one["grocery_id"] is None for one in bought] == [False, False, False, True]
    assert db_session.query(Ingredient).filter_by(name="paper towel").count() == 0

    for one in bought:
        undo(client, one)
    assert (groceries(client), listed(client)) == (before, on_list)


def test_buying_what_the_plan_needs(client, db_session):
    seed_meal(db_session, [("leek", 2, "each")])
    line = {"name": "leek", "quantity": 2, "unit": "each"}
    bought = client.post("/shopping/buy", json={"line": line}).json()
    assert (groceries(client), planned(client), bought["line"]) == ([("leek", 2, "each")], [], None)
    undo(client, bought)
    assert (groceries(client), planned(client), listed(client)) == ([], ["leek"], [])
    assert client.post("/shopping/buy", json={}).status_code == 422


def test_things_on_the_list_are_not_planned_for_twice(client, db_session):
    seed_meal(db_session, [("leek", 4, "each"), ("rice", 2, "cup"), ("milk", 1, "cup"), ("carrot", 1, "each")])
    add(client, ("leeks", 1, "each"), ("rice", 1, "bag"), ("milk", None, None))
    plan = client.get("/shopping", params={"today": "2026-09-07"}).json()["plan"]
    assert [(line["name"], line["quantity"]) for line in plan] == [("leek", 3), ("carrot", 1)]


def test_joining_a_kitchen_brings_the_list(client, other_client):
    code = client.get("/me").json()["kitchen"]["invite_code"]
    add(client, ("milk", 1, "l"))
    add(other_client, ("milk", 1, "l"), ("Paper towels", None, None))
    joined = other_client.post("/households/join", json={"code": code, "bring_items": True})
    assert joined.status_code == 200
    assert listed(client) == [("milk", 2, "l", []), ("Paper towels", None, None, [])]
