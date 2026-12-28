import gzip
import json
from datetime import date

import pytest

from app.library import index
from app.library.load import DEFAULT
from app.safe_fetch import FetchError
from app.models import Ingredient, InventoryItem, MealPlanEntry, Recipe, RecipeIngredient
from app.tastes import LABELS, Label
from tests.conftest import HOME, OTHER


def ingredient(db_session, name):
    row = db_session.query(Ingredient).filter_by(name=name).first()
    if row is None:
        row = Ingredient(name=name)
        db_session.add(row)
        db_session.flush()
    return row


def add_recipe(db_session, name, needs, household_id=None, **fields):
    recipe = Recipe(name=name, instructions="Chop.\nCook.", household_id=household_id, **fields)
    recipe.ingredients = [
        RecipeIngredient(ingredient=ingredient(db_session, need), quantity=1, unit="each", raw_text=f"1 {need}", position=i)
        for i, need in enumerate(needs)
    ]
    db_session.add(recipe)
    db_session.commit()
    return recipe


def stock(db_session, *names, household_id=HOME):
    for name in names:
        db_session.add(InventoryItem(ingredient=ingredient(db_session, name), household_id=household_id, quantity=1, unit="each"))
    db_session.commit()


def home(client):
    return client.get("/recipes/home").json()


def search(client, **params):
    return client.get("/recipes", params=params).json()


def names(cards):
    return [card["name"] for card in cards]


def test_home_has_every_meal_with_the_best_match_first(client, db_session):
    stock(db_session, "chicken breast", "rice", "onion")
    add_recipe(db_session, "Chicken rice", ["chicken", "rice", "salt", "vegetable oil"])
    add_recipe(db_session, "Chicken pilaf", ["chicken", "rice", "onion", "carrot", "celery"])
    add_recipe(db_session, "Chicken soup", ["chicken", "onion", "carrot", "celery"])
    add_recipe(db_session, "Beef stew", ["beef"])
    add_recipe(db_session, "Rice pudding", ["rice"], kind="dessert")

    body = home(client)

    assert names(body["different"]["results"]) == ["Chicken rice", "Chicken pilaf"]
    card, pilaf = body["different"]["results"]
    assert (card["missing"], card["needed"], card["percent"]) == ([], 2, 100)
    assert pilaf["percent"] == 60
    # Nothing is out of reach: what matches badly is still there, best first.
    assert names(body["more"]["results"]) == ["Chicken soup", "Beef stew"]
    assert body["more"]["total"] == 2
    assert (body["starter"], body["mine"]) == ([], [])


def test_best_match_first_then_the_one_that_uses_more(client, db_session):
    stock(db_session, "egg", "potato", "cheddar", "onion")
    add_recipe(db_session, "Small and ready", ["egg", "potato"])
    add_recipe(db_session, "Big and ready", ["egg", "potato", "cheddar"])
    add_recipe(db_session, "Two of three", ["egg", "potato", "leek"])
    add_recipe(db_session, "Four of five", ["egg", "potato", "cheddar", "onion", "leek"])
    assert names(home(client)["different"]["results"]) == [
        "Big and ready", "Small and ready", "Four of five", "Two of three"]


def test_groups_page_on_past_the_home_page(client, db_session):
    stock(db_session, "rice")
    for number in range(30):
        add_recipe(db_session, f"Stew {number:02}", ["beef"])
    assert (len(home(client)["more"]["results"]), home(client)["more"]["total"]) == (24, 30)
    assert len(search(client, kind="meal", group="more", page=2)["results"]) == 6
    assert search(client, kind="meal", group="for_you")["total"] == 0


def test_similar_recipes_fold_under_the_best_match(client, db_session, monkeypatch):
    monkeypatch.setattr(index, "_DISH_OF", {"a": "a", "b": "a", "c": "a"})
    stock(db_session, "egg", "potato")
    add_recipe(db_session, "Tortilla", ["egg", "potato", "onion", "leek"], library_key="a")
    add_recipe(db_session, "Spanish omelette", ["egg", "potato"], library_key="b")
    add_recipe(db_session, "Omelette de patatas", ["egg"], library_key="c")
    group = home(client)["different"]
    assert group["total"] == 1
    assert names(group["results"]) == ["Spanish omelette"]
    assert names(group["results"][0]["similar"]) == ["Omelette de patatas"]
    # A worse match for the same dish is in its own group, and search has them all together.
    assert names(home(client)["more"]["results"]) == ["Tortilla"]
    assert names(search(client)["results"][0]["similar"]) == ["Omelette de patatas", "Tortilla"]


def test_similar_recipes_are_in_the_library_and_in_one_group_each():
    groups = json.loads(DEFAULT.with_name("similar.json").read_text(encoding="utf-8"))
    keys = [key for group in groups for key in group]
    assert len(keys) == len(set(keys))
    assert all(len(group) > 1 for group in groups)
    assert set(keys) <= {record["key"] for record in json.loads(gzip.decompress(DEFAULT.read_bytes()))}


def test_home_for_an_empty_kitchen(client, db_session, monkeypatch):
    monkeypatch.setitem(LABELS, "stew", Label("American", "stew", known=3))
    add_recipe(db_session, "Quick stew", ["beef"], minutes=30, library_key="stew")
    add_recipe(db_session, "Something nobody knows", ["beef"], minutes=30)
    add_recipe(db_session, "Mine", ["egg"], household_id=HOME)
    body = home(client)
    assert names(body["starter"]) == ["Quick stew"]
    assert names(body["mine"]) == ["Mine"]
    assert [body[name]["total"] for name in index.GROUPS] == [0, 0, 0, 0]


def test_only_this_kitchens_recipes_and_stock_count(client, db_session):
    stock(db_session, "egg", household_id=OTHER)
    stock(db_session, "rice")
    add_recipe(db_session, "Theirs", ["rice"], household_id=OTHER)
    add_recipe(db_session, "Mine", ["rice"], household_id=HOME)
    add_recipe(db_session, "Eggs", ["egg"])
    add_recipe(db_session, "Gone", ["rice"], hidden=True)
    body = home(client)
    assert names(body["for_you"]["results"]) == ["Mine"]
    assert body["for_you"]["results"][0]["mine"] is True
    assert names(body["more"]["results"]) == ["Eggs"]
    assert names(search(client)["results"]) == ["Mine", "Eggs"]


def test_own_version_replaces_the_library_one(client, other_client, db_session):
    original = add_recipe(db_session, "Original", ["rice"])
    add_recipe(db_session, "My version", ["rice"], household_id=HOME, copied_from_id=original.id)
    assert names(search(client)["results"]) == ["My version"]
    assert names(other_client.get("/recipes").json()["results"]) == ["Original"]


def test_search_matches_titles_before_ingredients(client, db_session):
    add_recipe(db_session, "Spring salad", ["green onion", "tomato"])
    add_recipe(db_session, "Tomato soup", ["tomato", "cream"])
    add_recipe(db_session, "Tomato tart", ["tomato"], kind="dessert")
    add_recipe(db_session, "Plain rice", ["rice"])
    assert set(names(search(client, q="tomatoes")["results"][:2])) == {"Tomato soup", "Tomato tart"}
    assert names(search(client, q="tomato")["results"])[2] == "Spring salad"
    # Every word has to be there, typing may be unfinished, and other names count.
    assert names(search(client, q="tomato and cream")["results"]) == ["Tomato soup"]
    assert names(search(client, q="toma sou")["results"]) == ["Tomato soup"]
    assert names(search(client, q="scallions")["results"]) == ["Spring salad"]
    assert search(client, q="zzz") == {"results": [], "total": 0}


def test_filters_leave_out_unknown_values(client, db_session):
    add_recipe(db_session, "Fast lean", ["rice"], minutes=30, calories=400, protein=25)
    add_recipe(db_session, "Slow rich", ["rice"], minutes=31, calories=501, protein=24.9)
    add_recipe(db_session, "Unknown", ["rice"])
    add_recipe(db_session, "Fast cake", ["egg"], kind="dessert", minutes=10)
    assert names(search(client, max_minutes=30, kind="meal")["results"]) == ["Fast lean"]
    assert names(search(client, nutrition="high_protein")["results"]) == ["Fast lean"]
    assert names(search(client, nutrition="lower_calorie")["results"]) == ["Fast lean"]
    assert names(search(client, kind="dessert")["results"]) == ["Fast cake"]
    assert client.get("/recipes", params={"nutrition": "healthy"}).status_code == 422


def test_search_pages(client, db_session):
    for number in range(30):
        add_recipe(db_session, f"Rice {number:02}", ["rice"])
    first, second = search(client, q="rice"), search(client, q="rice", page=2)
    assert (len(first["results"]), len(second["results"]), first["total"]) == (24, 6, 30)
    assert not set(names(first["results"])) & set(names(second["results"]))


def test_recipe_details(client, db_session):
    stock(db_session, "chicken thigh", "scallions")
    recipe = add_recipe(
        db_session, "Stir fry", ["chicken breast", "green onion", "salt"], minutes=20, calories=300,
        source_name="Wikibooks", source_url="https://en.wikibooks.org/wiki/Cookbook:Stir_Fry", servings_estimated=True)
    recipe.ingredients[1].quantity = recipe.ingredients[1].unit = None
    db_session.commit()

    body = client.get(f"/recipes/{recipe.id}").json()

    assert body["steps"] == ["Chop.", "Cook."]
    assert body["missing"] == ["chicken breast"]
    assert (body["source_name"], body["servings_estimated"], body["minutes"], body["mine"]) == ("Wikibooks", True, 20, False)
    chicken, onion, salt = body["ingredients"]
    assert (chicken["status"], chicken["related"], chicken["raw_text"]) == ("missing", ["chicken thigh"], "1 chicken breast")
    assert (onion["status"], onion["quantity"], onion["unit"]) == ("have", None, None)
    assert salt["status"] == "basic"


def test_too_little_still_counts_but_says_so(client, db_session):
    db_session.add(InventoryItem(ingredient=ingredient(db_session, "chicken breast"), household_id=HOME, quantity=1, unit="lb"))
    db_session.commit()
    recipe = add_recipe(db_session, "Roast", ["chicken breast"])
    line = recipe.ingredients[0]

    def read(quantity, unit):
        line.quantity, line.unit = quantity, unit
        db_session.commit()
        body = client.get(f"/recipes/{recipe.id}").json()
        assert (body["percent"], body["missing"], body["needed"]) == (100, [], 1)
        return body["ingredients"][0]["have_only"]

    assert read(2, "lb") == 1
    assert read(32, "oz") == 16
    assert read(1, "lb") is None
    # Pieces can't be compared with pounds, and "to taste" asks for no amount.
    assert read(4, "each") is None
    assert read(None, None) is None
    db_session.query(InventoryItem).update({"quantity": None, "unit": None})
    assert read(2, "lb") is None


def test_details_of_another_kitchens_recipe_are_404(client, db_session):
    recipe = add_recipe(db_session, "Theirs", ["rice"], household_id=OTHER)
    assert client.get(f"/recipes/{recipe.id}").status_code == 404
    assert client.delete(f"/recipes/{recipe.id}").status_code == 404
    assert client.get("/recipes/999").status_code == 404
    planned = client.post("/meal-plan", json={
        "week_start": "2026-09-07", "recipe_id": recipe.id, "servings": 1})
    assert planned.status_code == 404


def test_hidden_recipe_still_opens_from_the_plan(client, db_session):
    recipe = add_recipe(db_session, "Gone", ["rice"], hidden=True)
    assert client.get(f"/recipes/{recipe.id}").status_code == 200


def test_delete(client, db_session):
    library = add_recipe(db_session, "Library", ["rice"])
    mine = add_recipe(db_session, "Mine", ["rice"], household_id=HOME)
    entry = MealPlanEntry(household_id=HOME, week_start=date(2026, 9, 7), recipe_id=mine.id, servings=1)
    db_session.add(entry)
    db_session.commit()

    assert client.delete(f"/recipes/{library.id}").status_code == 403
    refused = client.delete(f"/recipes/{mine.id}")
    assert refused.status_code == 409
    assert "2026-09-07" in refused.json()["detail"]
    db_session.delete(entry)
    db_session.commit()
    assert client.delete(f"/recipes/{mine.id}").status_code == 204
    assert names(search(client)["results"]) == ["Library"]
    assert db_session.query(RecipeIngredient).count() == 1


NEW = {
    "name": " Weeknight chili ", "servings": 4, "minutes": 40,
    "ingredients": ["1 lb ground beef", "2 cans kidney beans, drained", "salt to taste"],
    "steps": ["Brown the beef.", "Add the rest."],
}


def test_preview_reads_a_link(client, monkeypatch):
    page = """<script type="application/ld+json">{"@type": "Recipe", "name": "Soup",
        "recipeIngredient": ["2 onions"], "recipeInstructions": "Boil."}</script>"""
    monkeypatch.setattr("app.routers.recipes.fetch_page", lambda url: page)
    body = client.post("/recipes/preview", json={"url": "https://x.test/soup"}).json()
    assert (body["name"], body["steps"], body["source_url"]) == ("Soup", ["Boil."], "https://x.test/soup")
    assert body["ingredients"][0]["name"] == "onion"


def test_preview_explains_what_went_wrong(client, monkeypatch):
    monkeypatch.setattr("app.routers.recipes.fetch_page", lambda url: "<p>Hi</p>")
    empty = client.post("/recipes/preview", json={"url": "https://x.test/"})
    assert (empty.status_code, "No recipe" in empty.json()["detail"]) == (422, True)

    def refuse(url):
        raise FetchError("That site couldn't be found")

    monkeypatch.setattr("app.routers.recipes.fetch_page", refuse)
    refused = client.post("/recipes/preview", json={"url": "https://x.test/"})
    assert (refused.status_code, refused.json()["detail"]) == (422, "That site couldn't be found")


def test_preview_reads_typed_lines(client):
    lines = client.post("/recipes/preview", json={"ingredients": ["2 cups rice", "12"]}).json()["ingredients"]
    assert [(line["name"], line["unclear"]) for line in lines] == [("rice", False), ("", True)]


def test_save_a_recipe(client, other_client, db_session):
    response = client.post("/recipes", json={**NEW, "source_url": "https://www.x.test/chili", "calories": 500, "protein": 30})
    assert response.status_code == 201
    body = response.json()
    assert (body["name"], body["mine"], body["servings_estimated"], body["calories"]) == ("Weeknight chili", True, False, 500)
    assert (body["source_name"], body["source_url"]) == ("x.test", "https://www.x.test/chili")
    assert [(i["raw_text"], i["ingredient_name"], i["quantity"], i["unit"]) for i in body["ingredients"]] == [
        ("1 lb ground beef", "ground beef", 1, "lb"),
        ("2 cans kidney beans, drained", "kidney bean", 2, "can"),
        ("salt to taste", "salt", None, None),
    ]
    assert body["steps"] == NEW["steps"]
    assert names(home(client)["mine"]) == ["Weeknight chili"]
    assert other_client.get(f"/recipes/{body['id']}").status_code == 404


@pytest.mark.parametrize("change", [
    {"name": "  "}, {"ingredients": []}, {"ingredients": ["  "]}, {"ingredients": ["("]}, {"servings": 0},
    {"source_url": "javascript:alert(1)"}, {"source_url": "ftp://x.test/a"}, {"source_url": "https://"}, {"name": "x" * 201},
])
def test_save_refuses_bad_input(client, db_session, change):
    assert client.post("/recipes", json={**NEW, **change}).status_code == 422
    assert db_session.query(Recipe).count() == 0


def test_a_step_with_line_breaks_stays_one_step(client):
    body = client.post("/recipes", json={**NEW, "steps": ["Chop\nfinely.", " "]}).json()
    assert body["steps"] == ["Chop finely."]


def edit(client, recipe_id, **changes):
    return client.patch(f"/recipes/{recipe_id}", json={**NEW, **changes})


def test_edit_your_own_recipe(client, db_session):
    saved = client.post("/recipes", json={**NEW, "calories": 500, "protein": 30}).json()
    body = edit(client, saved["id"], name="Chili", servings=8).json()
    # The same pot shared by twice as many people.
    assert (body["id"], body["name"], body["servings"], body["calories"], body["protein"]) == (saved["id"], "Chili", 8, 250, 15)
    body = edit(client, saved["id"], servings=8, ingredients=["1 lb ground beef"]).json()
    assert len(body["ingredients"]) == 1
    assert (body["calories"], body["protein"]) == (None, None)
    assert db_session.query(RecipeIngredient).count() == 1


def test_editing_a_library_recipe_makes_your_own_copy(client, other_client, db_session):
    original = add_recipe(
        db_session, "Original", ["rice"], kind="side", library_key="k", servings=4, servings_estimated=True,
        source_name="Wikibooks", source_url="https://en.wikibooks.org/wiki/Cookbook:X")
    # Read by the better parser when the library was built, so an unchanged line keeps its reading.
    original.ingredients[0].quantity, original.ingredients[0].unit = 225, "g"
    entry = MealPlanEntry(household_id=HOME, week_start=date(2026, 9, 7), recipe_id=original.id, servings=1)
    db_session.add(entry)
    db_session.commit()

    body = edit(client, original.id, name="Mine", kind="side", ingredients=["1 rice", "2 eggs"]).json()

    assert body["id"] != original.id
    assert (body["mine"], body["source_name"], body["source_url"], body["kind"]) == (
        True, "Wikibooks", "https://en.wikibooks.org/wiki/Cookbook:X", "side")
    assert [(i["quantity"], i["unit"]) for i in body["ingredients"]] == [(225, "g"), (2, "each")]
    db_session.refresh(original)
    assert (original.name, len(original.ingredients), entry.recipe_id) == ("Original", 1, original.id)
    assert names(search(client)["results"]) == ["Mine"]
    assert names(other_client.get("/recipes").json()["results"]) == ["Original"]


def test_edit_refusals(client, db_session):
    theirs = add_recipe(db_session, "Theirs", ["rice"], household_id=OTHER)
    assert edit(client, theirs.id).status_code == 404
    mine = add_recipe(db_session, "Mine", ["rice"], household_id=HOME)
    assert edit(client, mine.id, ingredients=["("]).status_code == 422
    db_session.refresh(mine)
    assert (mine.name, len(mine.ingredients)) == ("Mine", 1)


@pytest.mark.parametrize("word", ["cookie", "cookies", "cooki", "smoothie", "smoothies", "pie", "pies", "curry", "curries"])
def test_search_finds_singular_and_plural_alike(client, db_session, word):
    for title in ("Oat Cookies", "Sugar Cookie", "Berry Smoothie", "Two Smoothies", "Apple Pie", "Mini Pies", "Lamb Curry", "Two Curries"):
        add_recipe(db_session, title, ["rice"])
    found = names(search(client, q=word)["results"])
    assert len(found) == 2
    assert all(word[:3] in title.lower() for title in found)


def test_a_guessed_number_of_servings_stays_a_guess_until_changed(client, db_session):
    guessed = add_recipe(db_session, "Guess", ["rice"], servings=4, servings_estimated=True)
    copy = edit(client, guessed.id, servings=4).json()
    assert copy["servings_estimated"] is True
    assert edit(client, copy["id"], servings=6).json()["servings_estimated"] is False


TOO_MANY = "Too many links for now. Try again in an hour, or type the recipe in."


def read_link(client):
    return client.post("/recipes/preview", json={"url": "https://x.test/soup"})


def test_reading_links_is_limited_per_person(client, client_for, monkeypatch):
    monkeypatch.setattr("app.routers.recipes.fetch_page", lambda url: "<p>Hi</p>")
    assert {read_link(client).status_code for _ in range(20)} == {422}
    refused = read_link(client)
    assert (refused.status_code, refused.json()["detail"]) == (429, TOO_MANY)
    assert read_link(client_for("sam")).status_code == 422
    # Typed lines fetch nothing.
    assert client.post("/recipes/preview", json={"ingredients": ["1 egg"]}).status_code == 200

    demo = client_for("visitor", is_anonymous=True)
    assert [read_link(demo).status_code for _ in range(6)] == [422] * 5 + [429]


def test_reading_links_is_limited_overall(client_for, monkeypatch):
    monkeypatch.setattr("app.routers.recipes.fetch_page", lambda url: "<p>Hi</p>")
    answers = [read_link(client_for(f"person-{number % 11}")).status_code for number in range(201)]
    assert answers == [422] * 200 + [429]
