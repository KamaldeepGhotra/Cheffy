from datetime import date

from app.ingredient_rules import HERBS_AND_SPICES, SEASONINGS, SPICES, SWAPS
from app.matching import canonical, seasoning_of
from app.models import InventoryItem
from tests.conftest import HOME
from tests.test_recipes_router import add_recipe, home, stock


def chosen(client):
    return [row["name"] for row in client.get("/seasonings").json() if row["on"]]


def switch(client, name, on=True):
    response = client.patch("/seasonings", json={"name": name, "on": on})
    assert response.status_code == 200
    return [row["name"] for row in response.json() if row["on"]]


def lines(client, recipe):
    return {line["ingredient_name"]: line for line in client.get(f"/recipes/{recipe.id}").json()["ingredients"]}


def test_every_name_finds_its_own_jar():
    for name, others in SEASONINGS.items():
        for other in (name, *others):
            assert seasoning_of(canonical(other)) in (name, None if other == "coriander" else name), other
    assert all(seasoning_of(spice) for spice in SPICES if spice != "coriander")
    assert SWAPS.keys() <= SEASONINGS.keys()
    for name, expected in {
        "ground cumin seeds": "cumin", "cumin powder": "cumin", "dried thyme": "dried thyme", "dry oregano": "dried oregano",
        "ground cinnamon": "cinnamon", "dry mustard": "mustard powder", "coriander powder": "ground coriander",
        "fresh thyme": None, "parsley": None, "mustard": None, "garlic": None, "ginger": None, "ground beef": None,
    }.items():
        assert seasoning_of(canonical(name)) == expected, name


def test_all_of_them_until_someone_picks(client, other_client):
    assert chosen(client) == [HERBS_AND_SPICES]
    assert switch(client, "cumin") == ["cumin"]
    assert switch(client, "Ground Paprika") == ["paprika", "cumin"]
    assert switch(client, "cumin", False) == ["paprika"]
    assert switch(client, HERBS_AND_SPICES) == [HERBS_AND_SPICES]
    assert switch(client, HERBS_AND_SPICES, False) == []
    assert chosen(other_client) == [HERBS_AND_SPICES]


def test_unknown_seasoning_is_422(client):
    assert client.patch("/seasonings", json={"name": "chicken", "on": True}).status_code == 422


def test_basics_and_seasonings_are_separate_lists(client):
    switch(client, "cumin")
    names = [row["name"] for row in client.get("/basics").json()]
    assert "cumin" not in names and HERBS_AND_SPICES not in names
    # Typed in the wrong place, it still ends up in the right one.
    client.patch("/basics", json={"name": "Paprika", "on": True})
    assert chosen(client) == ["paprika", "cumin"]
    switch(client, HERBS_AND_SPICES)
    client.patch("/basics", json={"name": "Paprika", "on": True})
    assert chosen(client) == [HERBS_AND_SPICES]


def test_missing_seasoning_is_shown_but_does_not_lower_the_match(client, db_session):
    stock(db_session, "chicken breast", "garlic")
    recipe = add_recipe(
        db_session, "Chicken", ["chicken breast", "salt", "paprika", "ground cumin", "garlic powder", "dried thyme"])
    assert {line["status"] for name, line in lines(client, recipe).items() if name != "chicken breast"} == {"basic"}
    switch(client, "paprika")
    switch(client, "chili powder")

    found = lines(client, recipe)
    assert {name: line["status"] for name, line in found.items()} == {
        "chicken breast": "have", "salt": "basic", "paprika": "have", "ground cumin": "missing",
        "garlic powder": "missing", "dried thyme": "missing"}
    assert [name for name, line in found.items() if not line["seasoning"]] == ["chicken breast"]
    assert {name: line["swap"] for name, line in found.items() if line["swap"]} == {
        "ground cumin": "chili powder", "garlic powder": "garlic"}
    body = client.get(f"/recipes/{recipe.id}").json()
    assert (body["percent"], body["needed"], body["missing"]) == (100, 1, [])
    assert body["missing_seasonings"] == ["cumin", "garlic powder", "dried thyme"]
    [card] = home(client)["different"]["results"]
    assert (card["percent"], card["needed"], card["missing"]) == (100, 1, [])


def test_swap_is_never_something_the_recipe_already_uses(client, db_session):
    switch(client, "chili powder")
    recipe = add_recipe(db_session, "Chili", ["ground cumin", "chili powder"])
    assert lines(client, recipe)["ground cumin"]["swap"] is None


def test_seasoning_among_the_groceries_counts(client, db_session):
    stock(db_session, "cumin", "rice")
    switch(client, "paprika")
    recipe = add_recipe(db_session, "Rice", ["rice", "ground cumin"])
    assert lines(client, recipe)["ground cumin"]["status"] == "have"
    assert chosen(client) == ["paprika", "cumin"]
    assert switch(client, "cumin", False) == ["paprika"]
    assert [item.ingredient.name for item in db_session.query(InventoryItem).filter_by(household_id=HOME)] == ["rice"]


def test_turning_one_off_leaves_other_kitchens_groceries(client, db_session, two_kitchens):
    from tests.conftest import OTHER
    stock(db_session, "cumin", household_id=OTHER)
    switch(client, "cumin", False)
    assert db_session.query(InventoryItem).filter_by(household_id=OTHER).count() == 1


def test_missing_seasonings_go_on_the_list_by_the_jar(client, db_session):
    switch(client, "paprika")
    recipe = add_recipe(db_session, "Chicken", ["chicken breast", "ground cumin", "paprika"])
    items = client.post(f"/shopping/recipes/{recipe.id}").json()
    assert [(item["name"], item["quantity"]) for item in items] == [("chicken breast", 1), ("cumin", None)]
    bought = client.post("/shopping/buy", json={"item_id": items[1]["id"]})
    assert bought.status_code == 200
    assert "cumin" in chosen(client)


def test_planned_meals_ask_for_missing_seasonings_once(client, db_session):
    recipe = add_recipe(db_session, "Chili", ["ground cumin", "cumin seed", "paprika"])
    today = date(2026, 9, 7)
    client.post("/meal-plan", json={"week_start": "2026-09-07", "day": 0, "recipe_id": recipe.id, "servings": 4})

    def plan():
        return [(line["name"], line["quantity"]) for line in client.get("/shopping", params={"today": today}).json()["plan"]]

    assert plan() == []
    switch(client, "paprika")
    assert plan() == [("cumin", None)]
    client.post(f"/shopping/recipes/{recipe.id}")
    assert plan() == []
