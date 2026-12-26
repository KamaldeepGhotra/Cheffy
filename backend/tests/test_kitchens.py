from datetime import date, datetime

import pytest

from app import kitchens
from app.models import Household, Ingredient, InventoryItem, MealPlanEntry, Profile, Recipe, RecipeIngredient
from tests.conftest import HOME, OTHER, make_kitchen
from tests.test_isolation import everything

WEEK = date(2026, 9, 7)


@pytest.fixture()
def code(db_session, two_kitchens):
    """The invite code of Kam and Sam's kitchen. Olive is the one who joins it."""
    return db_session.get(Household, HOME).invite_code


def ingredient(db, name):
    return db.query(Ingredient).filter_by(name=name).first() or Ingredient(name=name)


def add_stock(db, household_id, name, quantity, unit="each", day=1):
    db.add(InventoryItem(
        ingredient=ingredient(db, name), household_id=household_id, quantity=quantity, unit=unit,
        added_date=datetime(2026, 9, day)))
    db.commit()


def add_recipe(db, name, household_id=None, **fields):
    recipe = Recipe(name=name, instructions="x", household_id=household_id, servings=1, **fields)
    recipe.ingredients = [RecipeIngredient(ingredient=ingredient(db, "egg"), quantity=2, unit="each", raw_text="2 eggs")]
    db.add(recipe)
    db.commit()
    return recipe.id


def plan(db, household_id, recipe_id, who=None):
    entry = MealPlanEntry(household_id=household_id, week_start=WEEK, recipe_id=recipe_id, servings=1, assigned_to_id=who)
    db.add(entry)
    db.commit()
    return entry.id


def join(client, code, **body):
    return client.post("/households/join", json={"code": code, **body})


def stock(client):
    return sorted((i["ingredient_name"], i["quantity"], i["unit"], i["added_date"][:10]) for i in client.get("/inventory").json())


def titles(client):
    return sorted(card["name"] for card in client.get("/recipes").json()["results"])


def meals(client):
    return client.get("/meal-plan", params={"week_start": str(WEEK)}).json()


# --- inviting


def test_preview_names_the_kitchen_and_its_people(other_client, code):
    for typed in (code, code.lower(), f"{code[:3]}-{code[3:]}", f" {code[:3]} {code[3:]} "):
        response = other_client.get(f"/households/invites/{typed}")
        assert response.json() == {"kitchen_name": "Home", "member_names": ["Kam", "Sam"]}
    assert other_client.get("/households/invites/ZZZZZZ").status_code == 404


def test_reset_stops_the_old_code(client, other_client, code):
    new = client.post("/households/invite-code").json()["kitchen"]["invite_code"]
    assert new != code
    assert other_client.get(f"/households/invites/{code}").status_code == 404
    assert join(other_client, code).status_code == 404
    assert join(other_client, new).status_code == 200


def test_guessing_codes_is_limited(client, other_client, code):
    answers = [other_client.get("/households/invites/ZZZZZZ").status_code for _ in range(19)]
    answers += [join(other_client, "ZZZZZZ").status_code, join(other_client, code).status_code]
    assert answers == [404] * 20 + [429]
    assert client.get("/households/invites/ZZZZZZ").status_code == 404


def test_demo_users_cannot_share_and_demo_kitchens_cannot_be_joined(client_for, other_client, db_session, code):
    demo = kitchens.create_household(db_session, "Demo", is_demo=True)
    db_session.add(Profile(id="visitor", display_name="Guest", household_id=demo.id))
    db_session.commit()
    visitor = client_for("visitor", is_anonymous=True)
    assert visitor.get("/me").json()["kitchen"]["invite_code"] is None
    for response in (
        visitor.post("/households/invite-code"), visitor.get(f"/households/invites/{code}"),
        join(visitor, code), visitor.post("/households/leave"),
    ):
        assert response.status_code == 403
    assert other_client.get(f"/households/invites/{demo.invite_code}").status_code == 404
    assert join(other_client, demo.invite_code).status_code == 404


# --- joining


def test_join_with_an_empty_kitchen(client, other_client, db_session, code):
    body = join(other_client, code).json()
    assert body["kitchen"]["id"] == HOME
    assert [m["display_name"] for m in body["kitchen"]["members"]] == ["Kam", "Sam", "Olive"]
    assert db_session.query(Household).count() == 1


def test_joining_your_own_kitchen(client, code):
    response = join(client, code)
    assert (response.status_code, response.json()["detail"]) == (409, "You're already in this kitchen.")


def test_bring_adds_matching_stock_together(client, other_client, db_session, code):
    add_stock(db_session, HOME, "egg", 2, day=5)
    add_stock(db_session, HOME, "rice", 1, "cup", day=5)
    add_stock(db_session, OTHER, "egg", 3, day=2)
    add_stock(db_session, OTHER, "rice", 500, "g", day=2)
    add_stock(db_session, OTHER, "milk", 1, "l", day=2)
    assert join(other_client, code, bring_items=True).status_code == 200
    assert stock(client) == [
        ("egg", 5, "each", "2026-09-02"), ("milk", 1, "l", "2026-09-02"),
        ("rice", 1, "cup", "2026-09-05"), ("rice", 500, "g", "2026-09-02")]
    assert db_session.query(InventoryItem).count() == 4


def test_bring_things_without_an_amount(client, other_client, db_session, code):
    add_stock(db_session, HOME, "egg", None, None)
    add_stock(db_session, HOME, "rice", 1, "cup")
    add_stock(db_session, OTHER, "egg", 3)
    add_stock(db_session, OTHER, "rice", None, None)
    add_stock(db_session, OTHER, "milk", None, None)
    join(other_client, code, bring_items=True)
    assert [row[:3] for row in stock(client)] == [("egg", 3, "each"), ("milk", None, None), ("rice", 1, "cup")]


def test_bring_keeps_both_versions_of_an_edited_library_recipe(client, other_client, db_session, code):
    original = add_recipe(db_session, "Original")
    add_recipe(db_session, "Kam's version", HOME, copied_from_id=original)
    add_recipe(db_session, "Olive's version", OTHER, copied_from_id=original)
    assert join(other_client, code, bring_items=True).status_code == 200
    assert titles(client) == ["Kam's version", "Olive's version"]


def test_bring_an_edit_of_a_recipe_the_other_kitchen_planned(client, other_client, db_session, code):
    original = add_recipe(db_session, "Original")
    plan(db_session, HOME, original, "kam")
    add_recipe(db_session, "Olive's version", OTHER, copied_from_id=original)
    join(other_client, code, bring_items=True)
    assert titles(client) == ["Olive's version"]
    [meal] = meals(client)
    assert (meal["recipe_id"], meal["recipe_name"]) == (original, "Original")
    assert client.get(f"/recipes/{original}").status_code == 200


def test_bring_recipes_and_meals(client, other_client, db_session, code):
    add_recipe(db_session, "Omelette", HOME)
    mine = add_recipe(db_session, "Omelette", OTHER)
    plan(db_session, OTHER, mine, "olive")
    join(other_client, code, bring_items=True)
    assert titles(client) == ["Omelette", "Omelette"]
    [meal] = meals(client)
    assert (meal["recipe_id"], meal["assigned_to_id"]) == (mine, "olive")
    assert client.get(f"/recipes/{mine}").json()["mine"] is True


def test_a_meal_cooked_before_moving_can_still_be_undone(client, other_client, db_session, code):
    add_stock(db_session, HOME, "egg", 1)
    add_stock(db_session, OTHER, "egg", 6)
    entry = plan(db_session, OTHER, add_recipe(db_session, "Omelette", OTHER), "olive")
    assert other_client.post(f"/meal-plan/{entry}/cook").status_code == 200
    join(other_client, code, bring_items=True)
    assert stock(client)[0][1] == 1 + 4
    assert client.delete(f"/meal-plan/{entry}/cook").status_code == 200
    assert stock(client)[0][1] == 1 + 6


def test_not_bringing_deletes_only_your_old_kitchen(client, other_client, db_session, code):
    library = add_recipe(db_session, "Library")
    ours = add_recipe(db_session, "Ours", HOME)
    plan(db_session, HOME, ours, "kam")
    add_stock(db_session, HOME, "egg", 2)
    before = everything(db_session)

    plan(db_session, OTHER, add_recipe(db_session, "Theirs", OTHER, copied_from_id=library), "olive")
    plan(db_session, OTHER, library, "olive")
    add_stock(db_session, OTHER, "egg", 9)

    assert join(other_client, code, bring_items=False).status_code == 200
    assert everything(db_session) == before
    assert [household.id for household in db_session.query(Household)] == [HOME]


@pytest.mark.parametrize("thing", ["stock", "recipe", "meal"])
def test_having_anything_means_being_asked_first(other_client, db_session, code, thing):
    if thing == "stock":
        add_stock(db_session, OTHER, "egg", 1)
    elif thing == "recipe":
        add_recipe(db_session, "Theirs", OTHER)
    else:
        plan(db_session, OTHER, add_recipe(db_session, "Library"))
    before = everything(db_session)
    assert join(other_client, code).status_code == 409
    assert everything(db_session) == before
    assert other_client.get("/me").json()["kitchen"]["id"] == OTHER


def test_joining_from_a_shared_kitchen_leaves_its_things(client, client_for, db_session, code):
    shared = make_kitchen(db_session, "pat", "quinn", name="Flat 3").id
    recipe = add_recipe(db_session, "Flat stew", shared)
    plan(db_session, shared, recipe, "pat")
    plan(db_session, shared, recipe, "quinn")
    add_stock(db_session, shared, "egg", 7)

    # An answer about bringing things means the page thought Pat was alone.
    for answer in (True, False):
        assert join(client_for("pat"), code, bring_items=answer).status_code == 409
    assert join(client_for("pat"), code).json()["kitchen"]["id"] == HOME

    quinn = client_for("quinn")
    assert [meal["assigned_to_id"] for meal in meals(quinn)] == [None, "quinn"]
    assert (titles(quinn), stock(quinn)[0][1]) == (["Flat stew"], 7)
    assert (titles(client), stock(client), meals(client)) == ([], [], [])


@pytest.mark.parametrize("bring", [True, False])
def test_failing_halfway_changes_nothing(other_client, db_session, code, monkeypatch, bring):
    add_stock(db_session, HOME, "egg", 1)
    add_stock(db_session, OTHER, "egg", 1)
    plan(db_session, OTHER, add_recipe(db_session, "Theirs", OTHER), "olive")
    before = everything(db_session)
    real = kitchens.delete_household

    def fail(*args):
        real(*args)
        raise RuntimeError("power cut")

    monkeypatch.setattr(kitchens, "delete_household", fail)
    with pytest.raises(RuntimeError):
        join(other_client, code, bring_items=bring)
    db_session.rollback()  # what closing the request's session does
    assert everything(db_session) == before
    assert db_session.get(Profile, "olive").household_id == OTHER


# --- leaving


def test_leave_a_shared_kitchen(client, client_for, db_session, two_kitchens):
    recipe = add_recipe(db_session, "Ours", HOME)
    plan(db_session, HOME, recipe, "kam")
    plan(db_session, HOME, recipe, "sam")
    add_stock(db_session, HOME, "egg", 2)

    kitchen = client.post("/households/leave").json()["kitchen"]

    assert kitchen["id"] not in (HOME, OTHER)
    assert (kitchen["name"], kitchen["has_items"], len(kitchen["members"])) == ("Kam's kitchen", False, 1)
    sam = client_for("sam")
    assert [meal["assigned_to_id"] for meal in meals(sam)] == [None, "sam"]
    assert (titles(sam), stock(sam)[0][1]) == (["Ours"], 2)
    assert client.post("/households/leave").status_code == 409
