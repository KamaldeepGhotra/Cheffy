import pytest

import build
from clean import Line
from nutrition import Food, Nutrition, grams, nutrition

FOODS = {
    "flour": Food({"calories": 364, "protein": 10, "fat": 1, "carbs": 76}, 125 / 236.588, {}),
    "egg": Food({"calories": 143, "protein": 12.6, "fat": 9.5, "carbs": 0.7}, None, {"each": 50}),
    "beef": Food({"calories": 250, "protein": 20, "fat": 18, "carbs": 0}, None, {}),
    "vegetable oil": Food({"calories": 884, "protein": 0, "fat": 100, "carbs": 0}, 0.92, {}),
}
BEEF = Line("100 g beef", "beef", 100, "g")
UNKNOWN = Line("1 mystery", "mystery", 1, "each")


@pytest.mark.parametrize(("line", "expected"), [
    (Line("", "beef", 1, "lb"), 453.6),
    (Line("", "flour", 1, "cup"), 125),
    (Line("", "egg", 2, "each"), 100),
    (Line("", "egg", 1, "cup"), None),
    (Line("", "mystery", 1, "each"), None),
    (Line("", "beef"), None),
])
def test_grams(line, expected):
    assert grams(line, FOODS) == (pytest.approx(expected, abs=0.1) if expected else None)


def test_needs_ninety_percent_known():
    assert nutrition([BEEF] * 9 + [UNKNOWN], FOODS).calories == pytest.approx(2250)
    assert nutrition([BEEF] * 8 + [UNKNOWN], FOODS) is None


def test_staples_and_flavorings_do_not_lower_coverage():
    lines = [BEEF, Line("salt", "salt"), Line("water", "water", 1, "cup"), Line("basil to serve", "basil")]
    assert nutrition(lines, FOODS).calories == pytest.approx(250)
    # A staple with a known amount still adds its calories.
    assert nutrition([BEEF, Line("", "flour", 100, "g")], FOODS).calories == pytest.approx(614)


def test_frying_oil_makes_it_unknown():
    assert nutrition([BEEF, Line("oil for frying", "vegetable oil")], FOODS) is None
    assert nutrition([BEEF, Line("1 l oil", "vegetable oil", 1, "l")], FOODS) is None


def test_per_serving_needs_stated_servings_and_a_sensible_result():
    total = Nutrition(2000, 100, 80, 200)
    assert build.per_serving(total, 4) == {"calories": 500, "protein": 25, "fat": 20, "carbs": 50}
    assert build.per_serving(total, None) is None
    assert build.per_serving(total, 1) is None
    assert build.per_serving(None, 4) is None
