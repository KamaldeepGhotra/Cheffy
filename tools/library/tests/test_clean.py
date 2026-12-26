from pathlib import Path

import pytest

import clean
import sources
from clean import Line, parse_line

FIXTURES = Path(__file__).parent / "fixtures"


@pytest.fixture(scope="module")
def recipes():
    found = sources.read_public_domain(FIXTURES / "public-domain-recipes" / "content")
    found += sources.read_wikibooks(FIXTURES / "wikibooks" / "recipes_parsed.json")
    for recipe in found:
        recipe.ingredients = [parse_line(line) for line in recipe.lines if not clean.is_heading(line)]
    return {recipe.key: recipe for recipe in found}


def test_reads_a_wikibooks_recipe(recipes):
    soup = recipes["wikibooks:Mushroom_Soup"]
    assert (soup.title, soup.servings, soup.minutes, soup.category) == ("Mushroom Soup", 12, 60, "Soup recipes")
    assert len(soup.lines) == 8
    assert soup.steps[0].startswith("In a large pot over medium heat")
    assert soup.source_url == "https://en.wikibooks.org/wiki/Cookbook:Mushroom_Soup"


def test_reads_a_public_domain_recipe(recipes):
    pasta = recipes["public-domain-recipes:aglio-e-olio"]
    assert (pasta.title, pasta.servings, pasta.minutes) == ("Spaghetti aglio e olio", 4, 15)
    assert len(pasta.lines) == 5
    # Markdown links keep their words only.
    assert pasta.steps[0] == "Heat a large skillet on medium-high heat, start cooking the pasta."


@pytest.mark.parametrize(("text", "name", "quantity", "unit"), [
    ("8 oz (225 g) plain flour", "flour", 225, "g"),
    ("2 (15 oz) cans black beans, drained", "black bean", 30, "oz"),
    ("1 lb 4 oz beef", "beef", 1.25, "lb"),
    ("2 dl cream", "cream", 200, "ml"),
    ("500 g (1.1 lb) minced beef", "ground beef", 500, "g"),
    ("3 ea. beef steaks, ½ inch thick", "beef steak", 3, "each"),
    ("2 large cloves garlic, minced", "garlic", 2, "clove"),
    ("1 can chopped tomatoes", "canned tomato", 1, "can"),
    ("1 dozen eggs", "egg", 12, "each"),
    ("1 stick butter", "butter", 8, "tbsp"),
    ("Salt, to taste", "salt", None, None),
    ("14 oz (400 g) can of tomatoes", "canned tomato", 400, "g"),
    ("2-1/2 pounds chicken breasts", "chicken breast", 2.5, "lb"),
    ("½ large bunch each of dill, oregano, thyme, and parsley", "dill", 0.5, "bunch"),
    ("1/2-3/4 cup sugar", "sugar", 0.5, "cup"),
    ("2 tbsp butter or margarine", "butter", 2, "tbsp"),
    ("1 pound boneless, skinless chicken breasts, cut in three pieces", "chicken breast", 1, "lb"),
    ("8 bone-in, skin-on chicken thighs", "chicken thigh", 8, "each"),
    ("3 lbs (1350 g), chicken parts with skin removed", "chicken piece", 1350, "g"),
    ("40 g (4 Tbsp) plain (all-purpose) flour", "flour", 40, "g"),
    ("1 tbsp crushed red pepper", "red pepper flake", 1, "tbsp"),
    ("1 plate (500 g) cooked rice", "rice", 500, "g"),
    ("1 side (1.5–2 lb) of sockeye salmon", "sockeye salmon", 1.5, "lb"),
    ("¼ cup nước mắm", "fish sauce", 0.25, "cup"),
])
def test_parse_line(text, name, quantity, unit):
    line = parse_line(text)
    assert (line.name, line.unit) == (name, unit)
    assert line.quantity == pytest.approx(quantity) if quantity else line.quantity is None
    assert line.raw == text


@pytest.mark.parametrize(("text", "minutes"), [
    ("1 h 30 min", 90), ("1½ hours", 90), ("½ hour", 30), ("30–45 minutes", 45), ("1 day", 1440),
    ("Prep: 10 minutesCooking: 30 minutesTotal: 42 minutes", 42), ("Prep: 20 minutesBaking: 60 minutes", 80),
    ("20 minutesor 40 minutes if you peel the shrimp", 20), ("About an hour", None), (None, None),
])
def test_read_minutes(text, minutes):
    assert sources.read_minutes(text) == minutes


@pytest.mark.parametrize(("text", "servings"), [
    ("4", 4), ("6–8", 6), ("4 servings", 4), ("4 persons", 4), ("36 cookies", None), ("Varies", None), ("36", None),
])
def test_read_servings(text, servings):
    assert sources.read_servings(text) == servings


def recipe_with(understood, unknown):
    lines = [Line("1 onion", "onion", 1, "each")] * understood + [Line("??", "")] * unknown
    return sources.RawRecipe("k", "T", "s", "u", "", [], ["a", "b"], ingredients=lines)


def test_usable_needs_four_lines_in_five():
    assert clean.is_usable(recipe_with(4, 1))
    assert not clean.is_usable(recipe_with(3, 1))
    assert not clean.is_usable(recipe_with(2, 0))


def test_excluded_recipe_is_not_usable(recipes):
    assert not clean.is_usable(recipes["wikibooks:Placenta_Stew"])


def test_duplicates_need_the_same_title_and_ingredients(recipes):
    first = recipes["wikibooks:Limoncello"]
    second = recipes["public-domain-recipes:limoncello"]
    assert clean.drop_duplicates([first, second]) == [first]
    other = sources.RawRecipe("k", "Limoncello", "s", "u", "", [], [], ingredients=[Line("1 egg", "egg", 1, "each")])
    assert clean.drop_duplicates([first, other]) == [first, other]


@pytest.mark.parametrize(("key", "kind"), [
    ("Mushroom_Soup", "meal"), ("Texas_Brisket_Sandwiches", "meal"), ("Taco_Meat", "meal"),
    ("Pancetta_Fusilli_with_Herb_Shallot_Cream", "meal"), ("Barbecue_Sauce_(Sweet)", "side"), ("Onion_Dip", "side"),
    ("Banana_Cream_Pie_II", "dessert"), ("Masala_Chai_I", "drink"), ("Whole_Wheat_Waffles", "bread"),
])
def test_kind(recipes, key, kind):
    assert clean.kind_of(recipes[f"wikibooks:{key}"]) == kind
