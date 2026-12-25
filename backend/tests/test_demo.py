from datetime import datetime, timedelta, timezone

import pytest

from app import demo
from app.library.load import load_library
from app.models import Household, Ingredient, InventoryItem, MealPlanEntry, Profile, Recipe
from tests.conftest import make_kitchen


@pytest.fixture()
def library(db_session):
    """The real file, so the sample can't drift away from what ships."""
    load_library(db_session)


def visitor(client_for, name="visitor"):
    return client_for(name, is_anonymous=True, email=None)


def this_week():
    today = datetime.now(timezone.utc).date()
    return str(today - timedelta(days=today.weekday()))


def test_demo_kitchen_has_something_on_every_page(client_for, db_session, library):
    client = visitor(client_for)
    me = client.get("/me").json()
    assert (me["is_demo"], me["display_name"], me["kitchen"]["name"]) == (True, "Guest", "Demo kitchen")
    assert me["kitchen"]["invite_code"] is None

    assert 14 <= len(client.get("/inventory").json()) == len(demo.STOCK) <= 18
    planned = client.get("/meal-plan", params={"week_start": this_week()}).json()
    # As many as the sample lists, so every one of its recipes is still in the library.
    assert len(planned) == len(demo.MEALS) == 4
    assert None in [meal["day"] for meal in planned]
    home = client.get("/recipes/home").json()
    assert len(home["cook_now"]) >= 3
    assert len(home["small_shop"]) >= 5
    groceries = client.get("/grocery-list", params={"week_start": this_week()}).json()
    assert groceries["need"] and groceries["have"]
    assert client.post(f"/meal-plan/{planned[-1]['id']}/cook").status_code == 200
    # Coming back later is the same kitchen, not a new one.
    assert client.get("/me").json()["kitchen"]["id"] == me["kitchen"]["id"]
    assert db_session.query(Household).count() == 1


def test_each_visitor_has_their_own(client_for, library):
    one, two = visitor(client_for, "one"), visitor(client_for, "two")
    two_before = two.get("/inventory").json()
    for item in one.get("/inventory").json():
        one.delete(f"/inventory/{item['id']}")
    assert one.get("/inventory").json() == []
    assert two.get("/inventory").json() == two_before


def test_old_demo_kitchens_are_cleared_out_and_real_ones_never(client_for, db_session):
    real = make_kitchen(db_session, "kam")
    for name in ("old", "recent"):
        visitor(client_for, name).post("/recipes", json={
            "name": name, "servings": 1, "ingredients": ["1 egg"], "steps": []})
    old, recent = db_session.get(Profile, "old").household_id, db_session.get(Profile, "recent").household_id
    db_session.add_all([
        InventoryItem(ingredient_id=db_session.query(Ingredient).filter_by(name="egg").one().id,
                      household_id=real.id, quantity=1, unit="each"),
        Recipe(name="Kam's", instructions="x", household_id=real.id),
    ])
    now = datetime.now(timezone.utc)
    real.created_at = now - timedelta(days=400)
    db_session.get(Household, old).created_at = now - timedelta(days=7, minutes=1)
    db_session.get(Household, recent).created_at = now - timedelta(days=6)
    db_session.commit()

    visitor(client_for, "new").get("/me")

    db_session.expire_all()
    left = {household.id for household in db_session.query(Household)}
    assert old not in left and {real.id, recent} < left
    assert db_session.get(Profile, "old") is None
    for model in (InventoryItem, MealPlanEntry, Recipe):
        assert db_session.query(model).filter_by(household_id=old).count() == 0
    assert {r.name for r in db_session.query(Recipe)} == {"recent", "Kam's"}
    assert db_session.query(InventoryItem).filter_by(household_id=real.id).count() == 1

    # Someone returning after that simply gets a new one.
    assert visitor(client_for, "old").get("/me").json()["is_demo"] is True
