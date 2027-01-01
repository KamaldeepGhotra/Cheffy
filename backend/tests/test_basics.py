from app.ingredient_rules import BASICS, HERBS_AND_SPICES
from app.matching import basic_of, canonical
from app.models import InventoryItem
from tests.conftest import HOME
from tests.test_cooking import seed, stock as rows
from tests.test_recipes_router import add_recipe, home, names, stock


def basics(client):
    return {basic["name"]: basic["on"] for basic in client.get("/basics").json()}


def switch(client, name, on):
    response = client.patch("/basics", json={"name": name, "on": on})
    assert response.status_code == 200
    return {basic["name"]: basic["on"] for basic in response.json()}


def test_usual_basics(client):
    found = basics(client)
    assert [name for name, on in found.items() if on] == [name for name in BASICS if name != HERBS_AND_SPICES]
    assert [name for name, on in found.items() if not on] == ["butter", "olive oil", "garlic", "soy sauce"]


def test_each_kitchen_has_its_own(client, other_client):
    assert switch(client, "butter", True)["butter"] is True
    assert switch(client, "sugar", False)["sugar"] is False
    assert basics(client) == switch(client, "butter", True)
    assert (basics(other_client)["butter"], basics(other_client)["sugar"]) == (False, True)


def test_any_grocery_can_be_one(client):
    assert switch(client, "  Tortillas ", True)["tortilla"] is True
    assert "tortilla" not in switch(client, "tortilla", False)
    # Part of one that is listed, so it isn't listed twice.
    assert switch(client, "Salt", False)["salt and pepper"] is False
    assert basics(client) == switch(client, "water", True)


def test_bad_names_are_422(client):
    for name in ("", "  ", ",", "x" * 51):
        assert client.patch("/basics", json={"name": name, "on": True}).status_code == 422


def test_basics_leave_the_match_alone(client, db_session):
    stock(db_session, "rice")
    recipe = add_recipe(db_session, "Buttered rice", ["rice", "unsalted butter", "sugar"])

    def match():
        [card] = [card for group in ("different", "more") for card in home(client)[group]["results"]]
        body = client.get(f"/recipes/{recipe.id}").json()
        assert (body["needed"], body["percent"], body["missing"]) == (card["needed"], card["percent"], card["missing"])
        return card["needed"], card["percent"], card["missing"], [line["status"] for line in body["ingredients"]]

    assert match() == (2, 50, ["unsalted butter"], ["have", "missing", "basic"])
    switch(client, "butter", True)
    assert match() == (1, 100, [], ["have", "basic", "basic"])
    switch(client, "sugar", False)
    assert match() == (2, 50, ["sugar"], ["have", "basic", "missing"])


def test_olive_oil_covers_oil_but_not_the_other_way(client, db_session):
    stock(db_session, "rice")
    add_recipe(db_session, "Fried rice", ["rice", "oil"])
    add_recipe(db_session, "Olive rice", ["rice", "extra-virgin olive oil"])
    assert names(home(client)["different"]["results"]) == ["Fried rice"]
    switch(client, "cooking oil", False)
    assert home(client)["different"]["total"] == 0
    switch(client, "olive oil", True)
    assert names(home(client)["different"]["results"]) == ["Fried rice", "Olive rice"]


def test_cooking_leaves_basics_alone(client, db_session):
    entry = seed(db_session, [("flour", 100, "g"), ("rice", 100, "g")], [("flour", 500, "g"), ("rice", 500, "g")])
    client.post(f"/meal-plan/{entry}/cook")
    assert [quantity for _, _, quantity, _ in rows(db_session)] == [500, 400]


def test_cooking_leaves_unknown_amounts_and_says_so(client, db_session):
    entry = seed(db_session, [("rice", 100, "g")], [("rice", None, None)])
    assert client.post(f"/meal-plan/{entry}/cook").json()["check"][0]["name"] == "rice"
    [item] = db_session.query(InventoryItem).filter_by(household_id=HOME)
    assert item.quantity is None


def test_dried_spices_are_basics_but_fresh_ones_are_not():
    assert {basic_of(canonical(name)) for name in ("ground ginger", "mustard seeds", "dried thyme")} == {HERBS_AND_SPICES}
    assert [basic_of(canonical(name)) for name in ("fresh ginger", "thyme", "mustard")] == [None] * 3
