from datetime import date, datetime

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


def fill(db, household, name):
    """One item and one planned recipe that belong to this kitchen."""
    thing = Ingredient(name=name)
    recipe = Recipe(name=name, instructions="x", household_id=household.id)
    db.add_all([
        InventoryItem(ingredient=thing, household_id=household.id, quantity=1, unit="each"),
        MealPlanEntry(household_id=household.id, week_start=date(2026, 9, 7), recipe=recipe, servings=1),
    ])
    db.commit()


def everything_is_somewhere(db, count):
    db.rollback()
    return [db.query(model).count() for model in (InventoryItem, Recipe, MealPlanEntry)] == [count] * 3


def join(who, code, **body):
    return sign_in(who).post("/households/join", json={"code": code, **body})


def test_two_people_joining_each_other(pg):
    for turn in range(5):
        kam, olive = (make_kitchen(pg, f"{who}{turn}") for who in ("kam", "olive"))
        fill(pg, kam, f"a{turn}")
        fill(pg, olive, f"b{turn}")
        kam_code, olive_code = kam.invite_code, olive.invite_code
        pg.rollback()
        answers = together(
            lambda: join(f"kam{turn}", olive_code, bring_items=True),
            lambda: join(f"olive{turn}", kam_code, bring_items=True))
        assert sorted(answer.status_code for answer in answers) == [200, 404]
        homes = {sign_in(f"{who}{turn}").get("/me").json()["kitchen"]["id"] for who in ("kam", "olive")}
        assert len(homes) == 1
        assert everything_is_somewhere(pg, 2 * (turn + 1))


def test_someone_joins_you_while_you_join_another(pg):
    for turn in range(5):
        kam, olive, pat = (make_kitchen(pg, f"{who}{turn}") for who in ("kam", "olive", "pat"))
        fill(pg, kam, f"a{turn}")
        fill(pg, pat, f"b{turn}")
        kam_id, kam_code, olive_code = kam.id, kam.invite_code, olive.invite_code
        pg.rollback()
        # Kam says to throw the old kitchen away, just as Pat moves in and brings things.
        kams, pats = together(
            lambda: join(f"kam{turn}", olive_code, bring_items=False),
            lambda: join(f"pat{turn}", kam_code, bring_items=True))
        assert (kams.status_code, pats.status_code) in ((409, 200), (200, 404))
        pg.rollback()
        pats_things = pg.query(Recipe).filter_by(name=f"b{turn}").one()
        assert pats_things.household_id == sign_in(f"pat{turn}").get("/me").json()["kitchen"]["id"]
        if kams.status_code == 409:
            assert pg.query(Recipe).filter_by(name=f"a{turn}").one().household_id == kam_id


def test_demo_visitors_arriving_together(pg):
    def visit(who):
        return sign_in(who, is_anonymous=True, email=None).get("/me")

    visit("old")
    pg.query(Household).update({"created_at": datetime(2020, 1, 1)})
    pg.commit()
    # Each page load sends a few first requests, and they all find the old kitchen to clear.
    answers = together(*[lambda who=who: visit(who) for who in ("one", "two", "three") * 3])
    assert {answer.status_code for answer in answers} == {200}
    pg.rollback()
    assert {profile.id for profile in pg.query(Profile)} == {"one", "two", "three"}
    assert pg.query(Household).count() == 3


def test_two_people_changing_basics_both_count(pg):
    make_kitchen(pg, "kam", "sam")
    names = ["butter", "olive oil", "garlic", "soy sauce", "rice", "honey"]
    answers = together(*[
        lambda c=sign_in(("kam", "sam")[i % 2]), n=name: c.patch("/basics", json={"name": n, "on": True})
        for i, name in enumerate(names)])
    assert {answer.status_code for answer in answers} == {200}
    on = {basic["name"] for basic in sign_in("kam").get("/basics").json() if basic["on"]}
    assert on.issuperset(names)


def test_two_people_tick_off_the_same_thing(pg):
    make_kitchen(pg, "kam", "sam")
    egg = Ingredient(name="egg")
    pg.add(Recipe(name="Omelette", instructions="x", servings=1, ingredients=[RecipeIngredient(ingredient=egg)]))
    pg.commit()
    [item] = sign_in("kam").post("/shopping", json=[{"name": "eggs", "quantity": 12}]).json()
    answers = together(*[
        lambda c=sign_in(who): c.post("/shopping/buy", json={"item_id": item["id"]}) for who in ("kam", "sam") * 3])
    assert sorted(answer.status_code for answer in answers) == [200] + [404] * 5
    assert [row["quantity"] for row in sign_in("kam").get("/inventory").json()] == [12]
