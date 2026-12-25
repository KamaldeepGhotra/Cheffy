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
    assert "score" in body[0]
    assert [match["name"] for match in other] == ["chicken breast"]
