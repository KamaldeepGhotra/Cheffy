import json
import time

import pytest

from app.recipe_import import read_line, read_recipe

URL = "https://site.test/soup"
SOUP = {
    "@context": "https://schema.org", "@type": "Recipe", "name": "Tomato &amp; Basil Soup",
    "recipeYield": "4 servings", "totalTime": "PT1H30M",
    "recipeIngredient": ["1 1/2 cups rice", "salt to taste"],
    "recipeInstructions": [{"@type": "HowToStep", "text": "Chop."}, {"@type": "HowToStep", "text": "<b>Boil</b> it."}],
    "nutrition": {"calories": "350 kcal", "proteinContent": "12.5 g", "fatContent": "8 grams"},
}


def page(data):
    text = data if isinstance(data, str) else json.dumps(data)
    return f'<html><script type="application/ld+json">{text}</script></html>'


def read(**changes):
    return read_recipe(page({**SOUP, **changes}), URL)


def test_reads_a_plain_recipe():
    draft = read()
    assert (draft.name, draft.servings, draft.minutes) == ("Tomato & Basil Soup", 4, 90)
    assert draft.steps == ["Chop.", "Boil it."]
    assert [(line.text, line.quantity, line.unit, line.name, line.unclear) for line in draft.ingredients] == [
        ("1 1/2 cups rice", 1.5, "cup", "rice", False), ("salt to taste", None, None, "salt", False)]
    assert (draft.calories, draft.protein, draft.fat, draft.carbs) == (350, 12.5, 8, None)
    assert (draft.source_url, draft.source_name) == (URL, "site.test")


@pytest.mark.parametrize("data", [
    [{"@type": "WebSite"}, SOUP],
    {"@graph": [{"@type": "Person"}, SOUP]},
    {**SOUP, "@type": ["Recipe", "NewsArticle"]},
    {"@type": "WebPage", "mainEntity": SOUP},
])
def test_finds_the_recipe_wherever_it_is(data):
    assert read_recipe(page(data), URL).name == "Tomato & Basil Soup"


def test_sections_and_plain_text_steps():
    sections = [{"@type": "HowToSection", "name": "Sauce", "itemListElement": [{"@type": "HowToStep", "text": "Stir."}]}, "Serve."]
    assert read(recipeInstructions=sections).steps == ["Stir.", "Serve."]
    assert read(recipeInstructions="<p>Chop.</p><p>Boil.</p>").steps == ["Chop.", "Boil."]
    assert read(recipeInstructions="Chop.\nBoil.").steps == ["Chop.", "Boil."]
    assert read(recipeInstructions=None).steps == []


@pytest.mark.parametrize(("value", "servings"), [
    (["4", "4 servings"], 4), (6, 6), ("Serves 2-3", 2), (None, None), ("a crowd", None), ("0", None),
])
def test_servings(value, servings):
    assert read(recipeYield=value).servings == servings


def test_time_from_parts_when_there_is_no_total():
    assert read(totalTime=None, prepTime="PT10M", cookTime="P0DT1H").minutes == 70
    assert read(totalTime="soon").minutes is None


def test_html_is_never_kept():
    draft = read(name="<img src=x onerror=alert(1)>Soup", recipeIngredient=["&lt;script&gt;x&lt;/script&gt;1 egg"])
    assert draft.name == "Soup"
    assert "<" not in draft.ingredients[0].text


def test_broken_or_missing_data():
    good = page(SOUP)
    assert read_recipe(page("{not json") + good, URL).servings == 4
    assert read_recipe(page("[" * 100_000), URL) is None
    assert read_recipe("<html><p>Hello</p></html>", URL) is None
    assert read_recipe(page({"@type": "Recipe"}), URL) is None
    odd = read(recipeIngredient=[None, 3, {"a": 1}, "1 egg"], nutrition="low", recipeInstructions=[None, 5, {"text": None}])
    assert [line.text for line in odd.ingredients] == ["1 egg"]


@pytest.mark.parametrize(("text", "expected"), [
    ("1 1/2 cups rice", (1.5, "cup", "rice")),
    ("1½ cups of milk", (1.5, "cup", "milk")),
    ("½ tsp salt", (0.5, "tsp", "salt")),
    ("2-3 carrots, sliced", (2, "each", "carrot")),
    ("2 – 3 large eggs", (2, "each", "egg")),
    ("500g beef", (500, "g", "beef")),
    ("salt to taste", (None, None, "salt")),
    ("Fresh parsley, for serving", (None, None, "parsley")),
    ("1 (14 oz) can chickpeas, drained", (1, "can", "chickpea")),
    ("2 cloves garlic, minced", (2, "clove", "garlic")),
    ("a pinch of saffron", (1, "pinch", "saffron")),
    ("2 Tbsp. olive oil", (2, "tbsp", "olive oil")),
    ("0.5 l stock", (0.5, "l", "stock")),
    ("2 fl oz rum", (pytest.approx(59.1, abs=0.1), "ml", "rum")),
    ("1 lb ground beef (80/20)", (1, "lb", "ground beef")),
    ("▢ 1 onion", (1, "each", "onion")),
    ("1/0 cup sugar", (None, None, "sugar")),
    ("", (None, None, "")),
    ("1-inch piece ginger, grated", (1, "piece", "ginger")),
    ("1 2-inch piece of ginger", (1, "piece", "ginger")),
    ("5cm/2in piece ginger", (1, "piece", "ginger")),
    ("4 1-inch slices bread", (4, "slice", "bread")),
    ("1 cup packed brown sugar", (1, "cup", "brown sugar")),
    ("2 firmly packed cups spinach", (2, "cup", "spinach")),
    ("2 x 400g cans chopped tomatoes", (2, "can", "canned tomato")),
    ("6 medium-sized potatoes", (6, "each", "potato")),
    ("Two eggs", (2, "each", "egg")),
    ("One large carrot", (1, "each", "carrot")),
    ("pinch of salt", (1, "pinch", "salt")),
    ("Dash hot sauce", (1, "dash", "hot sauce")),
    ("Can openers", (None, None, "can opener")),
    ("1-1/2 cups flour", (1.5, "cup", "flour")),
    ("1-½ cups flour", (1.5, "cup", "flour")),
    ("1 and 1/2 cups flour", (1.5, "cup", "flour")),
    ("1/2-3/4 cup flour", (0.5, "cup", "flour")),
    ("1,000 g flour", (1000, "g", "flour")),
    ("1,5 dl cream", (150, "ml", "cream")),
    ("8-ounce package cream cheese", (8, "oz", "cream cheese")),
    ("2 8-oz. packages cream cheese", (2, "pack", "cream cheese")),
    ("3 15oz. cans black beans", (3, "can", "black bean")),
    ("400g can chopped tomatoes", (400, "g", "canned tomato")),
    ("1 lb / 500g beef mince / ground beef (, 20% fat (Note 2))", (1, "lb", "ground beef")),
    ("14 oz / 420g can red kidney beans (drained (1 can))", (14, "oz", "red kidney bean")),
    ("1 onion (, finely chopped (yellow, brown))", (1, "each", "onion")),
    ("1 heaped tsp hot chilli powder", (1, "tsp", "hot chili powder")),
    ("2 garlic cloves", (2, "clove", "garlic")),
    ("6 oz. tomato paste*", (6, "oz", "tomato paste")),
])
def test_read_line(text, expected):
    assert read_line(text) == expected


def test_unclear_lines_are_marked():
    lines = read(recipeIngredient=["12", "For the sauce:", "about 2 handfuls or so of whatever greens you like best", "1 egg"]).ingredients
    assert [line.unclear for line in lines] == [True, True, True, False]


def test_a_number_left_in_the_name_is_unclear():
    [line] = read(recipeIngredient=["2 cups 00 flour or 1/2 of something"]).ingredients
    assert line.unclear


def test_long_steps_reach_the_form_whole():
    long = "Stir well. " * 450
    assert read(recipeInstructions=long).steps == [long.strip()]
    assert len(read(recipeInstructions=["Stir."] * 120).steps) == 120


@pytest.mark.parametrize("changes", [
    {"name": "<script" * 100_000},
    {"name": "<" * 1_000_000},
    {"name": "<style>" * 100_000},
    {"recipeInstructions": ["<script" * 1000] * 150},
    {"recipeIngredient": ["(" * 900 + ")" * 900] * 500},
    {"video": [[]] * 500_000, "@type": "Thing"},
])
def test_hostile_pages_do_not_hang_the_server(changes):
    text = page({**SOUP, **changes})
    start = time.perf_counter()
    read_recipe(text, URL)
    assert time.perf_counter() - start < 1.5
