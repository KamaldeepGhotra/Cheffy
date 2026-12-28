import gzip
import json

import pytest

from app.library.load import DEFAULT
from app.tastes import AVOID, CUISINES, DISHES, LABELS, Label, contains
from tests.conftest import HOME
from tests.test_recipes_router import add_recipe, home, names, search, stock


@pytest.fixture()
def menu(db_session, monkeypatch):
    """Dishes that one bag of rice covers, unless the name says otherwise."""
    for name, needs, label in (
        ("Fried rice", ["rice"], Label("Chinese", "rice", known=3)),
        ("Risotto", ["rice"], Label("Italian", "rice", known=2)),
        ("Panissa", ["rice"], Label("Italian", "rice", known=1)),
        ("Waakye", ["rice"], Label("African", "rice", known=1)),
        ("Plain rice", ["rice"], Label("", "rice", known=3, full_meal=False)),
        ("Lasagna, a small shop", ["pasta", "tomato", "beef", "rice"], Label("Italian", "pasta", known=3)),
        ("Lasagna, nothing on hand", ["pasta", "tomato", "beef"], Label("Italian", "pasta", known=3)),
        ("Lasagna, a big shop", ["pasta", "tomato", "beef", "ricotta", "rice"], Label("Italian", "pasta", known=3)),
    ):
        monkeypatch.setitem(LABELS, name, label)
        add_recipe(db_session, name, needs, library_key=name, minutes=20)
    stock(db_session, "rice")


def like(client, *likes, avoid=()):
    response = client.put("/me/tastes", json={"likes": likes, "avoid": avoid})
    assert response.status_code == 200
    return response.json()


def groups(client):
    body = home(client)
    return {name: names(body[name]["results"]) for name in ("for_you", "shop", "different", "more")}


def test_without_likes_well_known_full_meals_come_first(client, menu):
    assert groups(client) == {
        "for_you": ["Fried rice"],
        "shop": ["Lasagna, a small shop"],
        "different": ["Risotto", "Panissa", "Waakye"],
        "more": ["Lasagna, a big shop", "Lasagna, nothing on hand", "Plain rice"],
    }


def test_liking_a_cuisine_brings_in_its_less_known_dishes(client, menu):
    like(client, "Italian")
    assert groups(client) == {
        "for_you": ["Risotto", "Panissa"],
        "shop": ["Lasagna, a small shop"],
        "different": ["Fried rice", "Waakye"],
        "more": ["Lasagna, a big shop", "Lasagna, nothing on hand", "Plain rice"],
    }


def test_liking_a_kind_of_dish_leaves_out_what_few_people_know(client, menu):
    like(client, "Rice dishes")
    assert groups(client)["for_you"] == ["Fried rice", "Risotto"]
    assert groups(client)["shop"] == []


def test_paging_a_group_uses_the_same_tastes(client, menu):
    like(client, "Italian")
    found = search(client, kind="meal", group="for_you")
    assert names(found["results"]) == ["Risotto", "Panissa"]


def test_own_recipes_always_suit(client, db_session, menu):
    add_recipe(db_session, "Gran's rice", ["rice"], household_id=HOME)
    like(client, "Italian")
    assert groups(client)["for_you"][0] == "Gran's rice"


def test_left_out_food_is_only_there_when_asked_for(client, menu):
    like(client, avoid=["Beef"])
    assert groups(client)["shop"] == []
    assert not [name for name in names(search(client)["results"]) if "Lasagna" in name]
    assert search(client, q="lasagna")["total"] == 3
    assert search(client, q="beef")["total"] == 3


def test_an_empty_kitchen_starts_with_what_they_like(client, db_session, menu):
    for item in client.get("/inventory").json():
        client.delete(f"/inventory/{item['id']}")
    like(client, "African")
    assert names(home(client)["starter"]) == ["Waakye"]


def test_words_are_still_answered_by_best_match(client, menu):
    # Browsing puts known dishes first. A search is for something in particular.
    like(client, "Italian")
    assert names(search(client, q="rice")["results"])[:2] == ["Fried rice", "Plain rice"]


def test_each_person_has_their_own(client, client_for, menu):
    assert home(client)["tastes_chosen"] is False
    saved = like(client, "Italian", "Pizza", avoid=["Pork"])
    assert (saved["likes"], saved["avoid"]) == (["Italian", "Pizza"], ["Pork"])
    assert client.get("/me/tastes").json() == saved
    assert home(client)["tastes_chosen"] is True

    sam = client_for("sam")  # shares the kitchen
    assert (sam.get("/me/tastes").json()["likes"], home(sam)["tastes_chosen"]) == ([], False)
    assert groups(sam)["for_you"] == ["Fried rice"]


def test_skipping_counts_as_answering(client):
    like(client)
    assert home(client)["tastes_chosen"] is True


@pytest.mark.parametrize("body", [{"likes": ["Klingon"], "avoid": []}, {"likes": [], "avoid": ["Italian"]}, {}])
def test_only_what_is_offered_can_be_picked(client, body):
    assert client.put("/me/tastes", json=body).status_code == 422


@pytest.mark.parametrize(("name", "ingredients", "found"), [
    ("Chili", ["ground beef", "kidney bean"], {"Beef", "All meat"}),
    ("Carbonara", ["spaghetti", "pancetta"], {"Pork", "All meat"}),
    ("Gumbo", ["shrimp", "andouille sausage"], {"Pork", "Fish and seafood", "All meat"}),
    ("Caesar salad", ["anchovies in oil"], {"Fish and seafood"}),
    ("Soup", ["chicken broth"], {"All meat"}),
    ("Pork chops", ["chop"], {"Pork", "All meat"}),
    ("Bean burger", ["kidney bean", "hamburger bun", "goat cheese", "quail egg"], set()),
    ("Meatballs (Vegetarian)", ["tofu", "vegetarian bacon", "ground beef substitute"], set()),
    ("Rice", ["graham cracker", "champagne vinegar", "collard green", "béchamel"], set()),
])
def test_what_a_recipe_contains(name, ingredients, found):
    assert contains(name, ingredients) == found


def test_every_library_meal_has_a_label_the_app_understands():
    records = json.loads(gzip.decompress(DEFAULT.read_bytes()))
    assert LABELS.keys() == {record["key"] for record in records if record["kind"] == "meal"}
    assert {label.cuisine for label in LABELS.values()} - {""} == set().union(*CUISINES.values())
    assert {label.dish for label in LABELS.values()} - {"sweet", "other"} == set().union(*DISHES.values())
    assert {label.known for label in LABELS.values()} == {1, 2, 3}
    assert len(AVOID) == 4
