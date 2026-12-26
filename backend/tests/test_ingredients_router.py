from app.models import Ingredient, InventoryItem, Recipe, RecipeIngredient
from tests.conftest import HOME


def test_search_suggests_common_and_own_ingredients_only(client, other_client, db_session):
    common = Ingredient(name="chicken breast")
    mine = Ingredient(name="chicken nugget")
    rare = Ingredient(name="chicken of the wood")
    db_session.add_all([common, mine, rare])
    for number in range(5):
        db_session.add(Recipe(name=f"R{number}", instructions="x", ingredients=[RecipeIngredient(ingredient=common)]))
    db_session.add(Recipe(name="Odd", instructions="x", ingredients=[RecipeIngredient(ingredient=rare)]))
    db_session.add(InventoryItem(ingredient=mine, household_id=HOME, quantity=1, unit="each"))
    db_session.commit()

    body = client.get("/ingredients/search", params={"q": "chicken"}).json()
    other = other_client.get("/ingredients/search", params={"q": "chicken"}).json()

    assert {match["name"] for match in body} == {"chicken breast", "chicken nugget"}
    assert [match["name"] for match in other] == ["chicken breast"]


def test_another_kitchens_words_are_never_suggested(client, other_client, db_session):
    for number in range(6):
        saved = other_client.post("/recipes", json={
            "name": f"R{number}", "servings": 1, "ingredients": ["1 chickenx"], "steps": []})
        assert saved.status_code == 201
    assert client.get("/ingredients/search", params={"q": "chickenx"}).json() == []
    assert len(other_client.get("/ingredients/search", params={"q": "chickenx"}).json()) == 1


def test_another_kitchens_misspelling_never_captures_yours(client, other_client):
    def add(who, name):
        body = who.post("/inventory", json={"ingredient_name": name, "quantity": 1, "unit": "each"}).json()
        return body["ingredient_id"], body["ingredient_name"]

    theirs = add(other_client, "chickken")
    assert add(client, "chicken")[1] == "chicken"
    # The very same name is the same thing, whoever typed it first.
    assert add(client, "chickken") == theirs


def suggest(client, typed, limit=5):
    return [match["name"] for match in client.get("/ingredients/search", params={"q": typed, "limit": limit}).json()]


def test_suggestions_start_with_what_was_typed(client, db_session):
    uses = {"chickpea": 9, "chicken": 6, "chicken breast": 8, "boneless chicken breast": 5, "smoked chicken": 7, "rice": 30}
    for name, count in uses.items():
        ingredient = Ingredient(name=name)
        for number in range(count):
            db_session.add(Recipe(name=f"{name} {number}", instructions="x", ingredients=[RecipeIngredient(ingredient=ingredient)]))
    db_session.commit()

    # The common ones first, then those with it further in, and each thing once.
    assert suggest(client, "chicken") == ["chicken breast", "chicken", "smoked chicken"]
    assert suggest(client, "Chick") == ["chickpea", "chicken breast", "chicken", "smoked chicken"]
    assert suggest(client, "chick", limit=1) == ["chickpea"]
    assert suggest(client, "chiken breast")[0] == "chicken breast"
    assert suggest(client, " ") == []
