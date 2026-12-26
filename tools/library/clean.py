"""Turn raw recipes into ones worth showing: parse ingredient lines, filter, drop duplicates, label."""

import re
import sys
from dataclasses import dataclass
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "backend"))

from ingredient_parser import parse_ingredient  # noqa: E402

from app.ingredient_rules import QUALIFIERS  # noqa: E402
from app.matching import canonical, is_staple, normalize_ingredient_name  # noqa: E402
from app.units import normalize_unit, to_base  # noqa: E402

from sources import RawRecipe  # noqa: E402

EXCLUDED = {
    line.split("  #")[0].strip()
    for line in (Path(__file__).parent / "exclude.txt").read_text(encoding="utf-8").splitlines()
} - {""}


@dataclass
class Line:
    raw: str
    name: str  # canonical, or empty when the line could not be understood
    quantity: float | None = None
    unit: str | None = None


# Units the app doesn't have, as (one it does, how many).
_CONVERT = {
    "pint": ("ml", 473.176), "quart": ("ml", 946.353), "gallon": ("ml", 3785.41), "fluid_ounce": ("ml", 29.5735),
    "centiliter": ("ml", 10), "milligram": ("g", 0.001),
    "tin": ("can", 1), "sachet": ("pack", 1), "packet": ("pack", 1), "pkg": ("pack", 1),
}
# "1 side (2 lb) of salmon": what holds or measures the food, read as another name for it.
_HOLDERS = {"side", "plate", "kati", "ea"}
_SIZES = re.compile(r"\b(?:extra|large|medium|small|big|generous|heaping|heaped|level|scant|good|whole|thick|thin)\b[- ]?", re.I)
_NO_AMOUNT = re.compile(r"to taste|optional|garnish|serv(?:e|ing)|as (?:needed|desired|required)|for \w+ing\b|topping", re.I)
_MINCED = re.compile(r"\b(?:minced|ground) (beef|pork|lamb|chicken|turkey|veal)\b|\b(beef|pork|lamb) mince\b", re.I)


def _amount(amount) -> tuple[float, str] | None:
    if hasattr(amount, "amounts"):  # "1 lb 4 oz"
        parts = [_amount(part) for part in amount.amounts]
        if None in parts or len({to_base(1, unit)[0] for _, unit in parts}) != 1:
            return None
        unit = parts[0][1]
        return sum(to_base(q, u)[1] for q, u in parts) / to_base(1, unit)[1], unit
    dozen = re.fullmatch(r"(\d+) dozen", str(amount.quantity))
    if dozen:
        return int(dozen.group(1)) * 12.0, "each"
    if isinstance(amount.quantity, str):
        return None
    unit = normalize_ingredient_name(_SIZES.sub("", str(amount.unit)))
    if "*" in unit:  # the parser multiplied two units together
        return None
    unit = {"glasse": "glass", "dashe": "dash", "pinche": "pinch", "bunche": "bunch", "size clove": "clove"}.get(unit, unit)
    unit, factor = _CONVERT.get(unit, (unit, 1))
    return float(amount.quantity) * factor, normalize_unit(unit)


def parse_line(text: str) -> Line:
    # "ea." reads as part of the name, and "dl" is unknown to the parser.
    readable = re.sub(r"\bea\.? ", " ", text)
    readable = re.sub(r"(\d) ?qts?\b", r"\1 quarts", readable)
    readable = re.sub(r"(\d+(?:\.\d+)?)\s*dl\b", lambda m: f"{float(m.group(1)) * 100:g} ml", readable, flags=re.I)
    readable = re.sub(r"(?<![\d/.])(\d+)-(\d+/\d+)", r"\1 \2", readable)  # "2-1/2" is two and a half
    readable = re.sub(r"\), (?!or\b)(?=[a-z])", ") ", readable, count=1)  # "3 lbs (1350 g), chicken parts"
    parsed = parse_ingredient(readable)
    names = [name.text for name in parsed.name if name.text.lower().rstrip("s.") not in _HOLDERS]
    if not names:
        return Line(text, "")
    name = names[0]
    minced = _MINCED.search(text)
    if minced and canonical(name) == (minced.group(1) or minced.group(2)).lower():
        name = f"ground {name}"

    amounts = []
    for amount in parsed.amount:
        got = _amount(amount)
        if got:
            amounts.append((got, getattr(amount, "SINGULAR", False)))
    best = None
    if amounts:
        # A weight compares best with stock and nutrition, metric first; then a volume; then a count.
        order = {"g": 0, "kg": 0, "oz": 1, "lb": 1}
        rank = lambda unit: order.get(unit, 2 if to_base(1, unit)[0] == "volume" else 3)  # noqa: E731
        (quantity, unit), each = min(amounts, key=lambda pair: rank(pair[0][1]))
        count, counted = amounts[0][0]
        # "2 (15 oz) cans" is 30 oz, but "14 oz (400 g) can" is one weight given twice.
        if each and counted != unit and to_base(1, counted)[0] not in ("mass", "volume"):
            quantity *= count
        best = (round(quantity, 3), unit)
        if any(unit == "can" for (_, unit), _ in amounts) and canonical(name).split()[-1] == "tomato":
            name = "canned tomato"
        if best[1] == "stick" and "butter" in name:
            best = (best[0] * 8, "tbsp")
    key = canonical(name)
    if not re.search(r"[a-z]{2}", key) or len(key.split()) > 6 or key in QUALIFIERS:
        key = ""
    if best is None or best[0] <= 0:
        return Line(text, key)
    return Line(text, key, *best)


def understood(line: Line) -> bool:
    return bool(line.name) and (line.quantity is not None or is_staple(line.name) or bool(_NO_AMOUNT.search(line.raw)))


def is_heading(text: str) -> bool:
    return text.endswith(":") or bool(re.match(r"for the \w+( \w+)?$", text, re.I))


def is_usable(recipe: RawRecipe) -> bool:
    lines = recipe.ingredients
    return (
        recipe.key not in EXCLUDED
        and len(lines) >= 3
        and len(recipe.steps) >= 2
        and sum(map(understood, lines)) / len(lines) >= 0.8
    )


def _title_key(title: str) -> str:
    title = re.sub(r"\(.*?\)", "", title.lower())
    title = re.sub(r"\b(?:i{1,3}|iv|v|vi{0,3}|recipe|easy|simple|basic|homemade|the best)\b|[^a-z ]", " ", title)
    return " ".join(sorted(title.split()))


def drop_duplicates(recipes: list[RawRecipe]) -> list[RawRecipe]:
    """Keep the first of any two recipes with the same title and mostly the same ingredients."""
    kept: list[RawRecipe] = []
    by_title: dict[str, list[set[str]]] = {}
    for recipe in recipes:
        names = {line.name for line in recipe.ingredients if line.name}
        same_title = by_title.setdefault(_title_key(recipe.title), [])
        if any(len(names & other) >= 0.5 * len(names | other) for other in same_title):
            continue
        same_title.append(names)
        kept.append(recipe)
    return kept


_KINDS = {
    "side": r"sauces?|gravy|salsas?|chutney|relish|dressing|vinaigrette|marinade|rub|seasoning|mix|blend|condiments?|dips?|"
            r"spreads?|pesto|mayonnaise|mayo|aioli|ketchup|catsup|mustard|stock|broth|bouillon|syrup|jam|jelly|marmalade|"
            r"preserves?|pickles?|butter|ghee|frosting|icing|glaze|filling|topping|batter|dough|crust|vinegar|oil|"
            r"side dish|appetizers?|snacks?|chips|crisps|fries|paste|pâté|pate|guacamole|hummus|croutons|raita|powder|(?:garam|chai|chaat) masala|"
            r"tzatziki|tapenade|jus|roux|yogurt|cheese|cream|milk|sour cream|popcorn|nuts",
    "drink": r"beverages?|drinks?|cocktails?|smoothies?|shakes?|milkshake|tea|chai|coffee|lemonade|limeade|punch|juice|wine|"
             r"beer|liqueur|eggnog|cocoa|hot chocolate|lassi|soda|latte|margarita|martini|mojito|daiquiri|mead|cider|"
             r"sangr[ií]a|kvass|limoncello|colada|toddy|water|horchata|grog|glögg|spritzer",
    "dessert": r"desserts?|cakes?|cupcakes?|cookies?|brownies?|blondies|puddings?|ice cream|gelato|candy|candies|confections?|"
               r"fudge|custard|cheesecake|meringues?|mousse|tarts?|cobbler|sweets?|biscotti|truffles?|sorbet|sherbet|"
               r"caramels?|toffee|taffy|donuts?|doughnuts?|pastry|pastries|marshmallows?|jello|parfait|halwa|kheer|"
               r"laddu|ladoo|trifle|crumble|sundae|macaroons?|shortbread|popsicles?|baklava|strudel|bars|frosting and icing|"
               r"curd|gingerbread|eclairs?|tiramisu|turnovers?|sweet rice|italian ice|banana split|parkin",
    "bread": r"breads?|rolls?|buns?|bagels?|flatbreads?|biscuits?|scones?|muffins?|naan|chapati|roti|focaccia|baguette|"
             r"ciabatta|tortillas?|cornbread|pita|sourdough|crackers?|pretzels?|swallow|croissants?|brioche|pancakes?|"
             r"waffles?|cr[eê]pes?|lefse|granola",
}
# "Pie" and "roll" alone are ambiguous: these make them dinner, or don't.
_MEAL = re.compile(
    r"\b(?:chicken|beef|pork|lamb|turkey|duck|fish|salmon|shrimp|prawns?|tuna|cod|steaks?|stew|curry|casserole|sandwich(?:es)?|"
    r"burgers?|soup|chili|chowder|pasta|spaghetti|noodles?|pizzas?|lasagna|roast|stir[- ]fry|tacos?|burritos?|omelette?s?|"
    r"risotto|biryani|meatballs?|meat|shepherd'?s|pot pie|spring rolls?|egg rolls?|cabbage rolls?|sausages?|ham|crab|lobster|"
    r"enchiladas?|ravioli|macaroni|quiche|frittata|salad|kebabs?)\b", re.I)
_SWEET = re.compile(
    r"\b(?:chocolate|vanilla|caramel|custard|cupcake|cheesecake|marzipan|"
    r"(?:apple|pumpkin|cherry|lemon|lime|pecan|peach|blueberry|strawberry|banana|coconut|cream|sugar|rhubarb|berry|raspberry|"
    r"pear|plum|raisin|meringue|impossible|sweet potato) (?:\w+ ){0,2}(?:pie|crisp|squares))\b", re.I)


def kind_of(recipe: RawRecipe) -> str:
    title = re.sub(r"\(.*?\)|\b[IVX]+\b\.?|,.*", "", recipe.title)
    title = re.split(r"\b(?:with|in|for|and|à|from|on)\b", title)[0].strip()
    # The end of a title says what the dish is: "Tomato Sauce", but "Sauce Chicken".
    for kind, words in _KINDS.items():
        if re.search(rf"\b(?:{words})$", title, re.I) and not re.search(r"\b(?:spring|egg|cabbage|meat|fish)[- ]?(?:rolls?|cakes?)$", title, re.I):
            return kind
    if _SWEET.search(recipe.title):
        return "dessert"
    if _MEAL.search(title):
        return "meal"
    for kind in ("dessert", "drink", "bread", "side"):
        if re.search(rf"\b(?:{_KINDS[kind]}|pie and tart|pies?)\b", recipe.category, re.I):
            return kind
    return "meal"
