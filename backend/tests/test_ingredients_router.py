from fastapi.testclient import TestClient
from app.main import app
from app.db import get_db
from app.models import Ingredient, InventoryItem, Recipe, RecipeIngredient


def make_client(db_session):
    def override_get_db():
        yield db_session

    app.dependency_overrides[get_db] = override_get_db
    return TestClient(app)


def test_search_suggests_common_and_own_ingredients_only(db_session):
    common = Ingredient(name="chicken breast")
    mine = Ingredient(name="chicken nugget")
    rare = Ingredient(name="chicken of the wood")
    db_session.add_all([common, mine, rare])
    for number in range(5):
        db_session.add(Recipe(name=f"R{number}", instructions="x", ingredients=[RecipeIngredient(ingredient=common)]))
    db_session.add(Recipe(name="Odd", instructions="x", ingredients=[RecipeIngredient(ingredient=rare)]))
    db_session.add(InventoryItem(ingredient=mine, household_id="roommates", quantity=1, unit="each"))
    db_session.commit()

    client = make_client(db_session)
    body = client.get("/ingredients/search", params={"q": "chicken", "household_id": "roommates"}).json()
    other = client.get("/ingredients/search", params={"q": "chicken", "household_id": "other"}).json()

    assert {match["name"] for match in body} == {"chicken breast", "chicken nugget"}
    assert "score" in body[0]
    assert [match["name"] for match in other] == ["chicken breast"]

    app.dependency_overrides.clear()
