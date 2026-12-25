from datetime import date

from sqlalchemy import text

from app.models import Household, Ingredient, InventoryItem, MealPlanEntry, Profile, Recipe, RecipeIngredient
from tests.conftest import make_kitchen
from tests.postgres.conftest import sign_in, together

EGG = {"ingredient_name": "egg", "quantity": 1, "unit": "each"}


def test_both_stock_changes_count(pg):
    make_kitchen(pg, "kam", "sam")
    clients = [sign_in("kam"), sign_in("sam")]
    clients[0].post("/inventory", json=EGG)
    answers = together(*[lambda c=clients[i % 2]: c.post("/inventory", json=EGG) for i in range(20)])
    assert {answer.status_code for answer in answers} == {200}
    [item] = clients[0].get("/inventory").json()
    assert item["quantity"] == 21


def test_first_adds_together_make_one_row(pg):
    make_kitchen(pg, "kam", "sam")
    together(*[lambda c=sign_in(who): c.post("/inventory", json=EGG) for who in ("kam", "sam") * 5])
    assert [item["quantity"] for item in sign_in("kam").get("/inventory").json()] == [10]


def test_cooking_during_an_add_loses_nothing(pg):
    household = make_kitchen(pg, "kam", "sam")
    egg = Ingredient(name="egg")
    recipe = Recipe(name="Omelette", instructions="x", servings=1)
    recipe.ingredients = [RecipeIngredient(ingredient=egg, quantity=3, unit="each")]
    pg.add_all([recipe, InventoryItem(ingredient=egg, household_id=household.id, quantity=100, unit="each")])
    pg.flush()
    entries = [
        MealPlanEntry(household_id=household.id, week_start=date(2026, 9, 7), recipe_id=recipe.id, servings=1)
        for _ in range(8)
    ]
    pg.add_all(entries)
    pg.commit()
    cook = [lambda e=entry.id: sign_in("kam").post(f"/meal-plan/{e}/cook") for entry in entries]
    add = [lambda: sign_in("sam").post("/inventory", json=EGG) for _ in range(8)]
    assert {answer.status_code for answer in together(*cook, *add)} == {200}
    assert [item["quantity"] for item in sign_in("kam").get("/inventory").json()] == [100 - 24 + 8]


def test_two_first_requests_make_one_kitchen(pg):
    answers = together(*[lambda: sign_in("new").get("/me") for _ in range(6)])
    assert {answer.status_code for answer in answers} == {200}
    assert len({answer.json()["kitchen"]["id"] for answer in answers}) == 1
    assert (pg.query(Profile).count(), pg.query(Household).count()) == (1, 1)


def test_two_kitchens_add_the_same_new_ingredient(pg):
    people = [f"person-{number}" for number in range(8)]
    for person in people:
        make_kitchen(pg, person)
    new = {"ingredient_name": "dragonfruit", "quantity": 1, "unit": "each"}
    answers = together(*[lambda c=sign_in(person): c.post("/inventory", json=new) for person in people])
    assert {answer.status_code for answer in answers} == {201}
    assert pg.query(Ingredient).filter_by(name="dragonfruit").count() == 1


def test_request_waiting_while_you_change_kitchens(pg, sessions):
    old, new = make_kitchen(pg, "kam", name="Old"), make_kitchen(pg, "olive", name="New")
    old_id, new_id = old.id, new.id
    client = sign_in("kam")

    with sessions() as mover:
        mover.execute(text("SELECT 1 FROM households WHERE id = :id FOR UPDATE"), {"id": old_id})

        def move():
            # Let the add reach the lock, then change kitchens under it.
            while not pg.execute(text("SELECT count(*) FROM pg_locks WHERE NOT granted")).scalar():
                pg.rollback()
            mover.get(Profile, "kam").household_id = new_id
            mover.commit()

        added, _ = together(lambda: client.post("/inventory", json=EGG), move)

    assert added.status_code == 201
    pg.rollback()
    assert [item.household_id for item in pg.query(InventoryItem)] == [new_id]


def test_two_recipes_with_the_same_new_names_in_opposite_order(pg):
    make_kitchen(pg, "kam")
    make_kitchen(pg, "olive")
    words = ["ackee", "borage", "callaloo", "dulse", "epazote", "feijoa", "galangal", "huitlacoche"]
    lines = [f"1 {word}" for word in words]

    def save(who, ingredients):
        return sign_in(who).post("/recipes", json={"name": "R", "servings": 1, "ingredients": ingredients, "steps": []})

    answers = together(lambda: save("kam", lines), lambda: save("olive", lines[::-1]))
    assert [answer.status_code for answer in answers] == [201, 201]
    assert pg.query(Ingredient).count() == len(words)
