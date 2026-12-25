"""Work out a recipe's calories, protein, fat and carbs from USDA FoodData Central (SR Legacy).

Only foods in foods.csv are used. Matching USDA descriptions automatically was tried first and was
too often wrong ("water" became water spinach), so each entry there was checked by hand.
"""

import csv
import re
from collections import defaultdict
from dataclasses import dataclass
from pathlib import Path

import clean  # puts the backend on the import path
from app.ingredient_rules import FAMILIES
from app.matching import is_staple
from app.units import to_base

NUTRIENTS = {"1008": "calories", "1003": "protein", "1004": "fat", "1005": "carbs"}
COVERAGE = 0.9
ML = {"cup": 236.588, "tbsp": 14.7868, "tablespoon": 14.7868, "tsp": 4.92892, "teaspoon": 4.92892, "fl oz": 29.5735}
# Too light to matter, but they must not count as unknown.
TINY = {"pinch": 0.4, "dash": 0.6, "sprig": 1.0, "drop": 0.05}
# Used for flavour, in amounts too small to change the numbers.
FLAVORINGS = re.compile(
    r"\b(?:oregano|marjoram|sage|tarragon|thyme|rosemary|basil|parsley|cilantro|dill|chive|mint|savory|herbs?|leaf|lemongrass|"
    r"galangal|saffron|seasoning|spices?|rub|masala|asafoetida|jeera|zest|peel|rind|garlic|ginger|salt|msg|smoke|extract|essence|"
    r"mustard|chil(?:i|e|ly|li)|jalapeño|jalapeno|habanero|cayenne|chipotle powder|tabasco|hot sauce|bouillon cube|stock cube|"
    r"bouquet garni|cardamom|cinnamon|peppercorn|pepper powder|lemon pepper|sumac|za'atar|food coloring|cooking spray|vinegar|"
    r"(?:mustard|celery|caraway|fennel|fenugreek|cumin|coriander|anise|nigella|poppy) seeds?|star anise|lemon wedge|capers?)$"
)
_ADJECTIVES = re.compile(
    r"^(?:(?:red|white|yellow|green|brown|sweet|baby|frozen|dry|standard|new|long|short|grain|medium-grain|waxy|baking|boiled|"
    r"red-skinned|vine|roma|hot|cooking|natural|full-fat|low-fat|part-skim|whole|shredded|smoked|streaky|canned|condensed|"
    r"strong|sharp|mild|aged|old|firm|young|button|cremini|portobello|shiitake|chestnut) )+"
)
_CUTS = re.compile(r" (?:florets?|fillet|steak|chunk|kernel|half|meat|cutlet|noodle|piece|thread|strip|stick|slice)$")
_GENERAL = {kind: general for general, kinds in FAMILIES.items() for kind in kinds}
OILS = re.compile(r"\boil$|^(?:lard|shortening|ghee)$")


@dataclass
class Food:
    per_100g: dict[str, float]
    grams_per_ml: float | None
    grams_per_unit: dict[str, float]


@dataclass
class Nutrition:
    calories: float
    protein: float
    fat: float
    carbs: float


def _read(folder: Path, name: str) -> list[dict]:
    with open(folder / name, encoding="utf-8", newline="") as file:
        return list(csv.DictReader(file))


def _portions(rows: list[dict]) -> tuple[float | None, dict[str, float]]:
    """Grams per millilitre, and grams for one medium piece, clove, slice and so on."""
    volumes, units = [], {}
    for row in rows:
        text = row["modifier"].lower()
        grams = float(row["gram_weight"]) / float(row["amount"] or 1)
        measure = next((m for m in ML if re.match(rf"{m}\b", text)), None)
        if measure:
            # Chopped or plain cups are what recipes mean, not pureed or whole.
            preference = 0 if text == measure else 1 if re.search(r"chopped|sliced|diced", text) else 2
            volumes.append((preference, grams / ML[measure]))
            continue
        word = text.split()[0].strip(",") if text else ""
        if word in ("clove", "slice", "stalk", "head", "bunch", "leaf", "stick"):
            units.setdefault(word, grams)
        elif word in ("medium", "fruit", "whole", "large", "small", "pepper", "piece", "onion") and (
            "each" not in units or word == "medium"
        ):
            units["each"] = grams
    return (min(volumes)[1] if volumes else None), units


def load_foods(usda: Path) -> dict[str, Food]:
    folder = next(Path(usda).glob("*/food.csv")).parent
    with open(Path(__file__).parent / "foods.csv", encoding="utf-8", newline="") as file:
        entries = list(csv.DictReader(file))
    wanted = {entry["fdc_id"] for entry in entries}

    amounts: dict[str, dict[str, float]] = defaultdict(dict)
    for row in _read(folder, "food_nutrient.csv"):
        if row["fdc_id"] in wanted and row["nutrient_id"] in NUTRIENTS:
            amounts[row["fdc_id"]][NUTRIENTS[row["nutrient_id"]]] = float(row["amount"])
    portions = defaultdict(list)
    for row in _read(folder, "food_portion.csv"):
        if row["fdc_id"] in wanted:
            portions[row["fdc_id"]].append(row)

    foods = {}
    for entry in entries:
        density, units = _portions(portions[entry["fdc_id"]])
        if entry["grams_per_cup"]:
            density = float(entry["grams_per_cup"]) / ML["cup"]
        # "each:213;can:400" adds to or overrides what USDA lists.
        for part in filter(None, entry["grams_per_unit"].split(";")):
            unit, weight = part.split(":")
            units[unit] = float(weight)
        foods[entry["name"]] = Food(amounts[entry["fdc_id"]], density, units)
    return foods


def find_food(name: str, foods: dict[str, Food]) -> Food | None:
    """The food itself, or the plain version of it: "roma tomato" is a tomato."""
    plain = _ADJECTIVES.sub("", name)
    for candidate in (name, _GENERAL.get(name), plain, _CUTS.sub("", plain)):
        if candidate in foods:
            return foods[candidate]
    return None


def grams(line: clean.Line, foods: dict[str, Food]) -> float | None:
    if line.quantity is None:
        return None
    kind, amount = to_base(line.quantity, line.unit)
    if kind == "mass":
        return amount
    if line.unit in TINY:
        return amount * TINY[line.unit]
    food = find_food(line.name, foods)
    if food is None:
        return None
    if kind == "volume":
        return amount * food.grams_per_ml if food.grams_per_ml else None
    per_unit = food.grams_per_unit.get(line.unit)
    return amount * per_unit if per_unit else None


def nutrition(lines: list[clean.Line], foods: dict[str, Food]) -> Nutrition | None:
    """For the whole recipe, or None when too much of it has no known weight."""
    total = dict.fromkeys(NUTRIENTS.values(), 0.0)
    counted = known = 0
    for line in lines:
        # Most frying oil stays in the pan, and nobody knows how much.
        if OILS.search(line.name) and (re.search(r"\bfry", line.raw, re.I) or (grams(line, foods) or 0) > 240):
            return None
        weight, food = grams(line, foods), find_food(line.name, foods)
        if not is_staple(line.name):
            counted += 1
            known += (weight is not None and food is not None) or bool(FLAVORINGS.search(line.name))
        if weight is not None and food is not None:
            for name in total:
                total[name] += food.per_100g.get(name, 0.0) * weight / 100
    if not counted or known < COVERAGE * counted:
        return None
    return Nutrition(**total)
