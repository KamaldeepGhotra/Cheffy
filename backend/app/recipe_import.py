"""Read a recipe out of a web page's schema.org data, and ingredient lines out of plain text.

Lighter than the parser that built the library, and wrong more often. People check the
result in a form before anything is saved.
"""

import html
import json
import re
from html.parser import HTMLParser
from urllib.parse import urlsplit

from app.matching import canonical
from app.schemas import Draft, DraftLine
from app.units import CANONICAL_UNITS, normalize_unit

MAX_LINES = 100

_FRACTIONS = {"¼": "1/4", "½": "1/2", "¾": "3/4", "⅓": "1/3", "⅔": "2/3", "⅛": "1/8", "⅜": "3/8", "⅝": "5/8", "⅞": "7/8"}
_NUMBER = r"\d+\s+\d+/\d+|\d+/\d+|\d*\.\d+|\d+"
_AMOUNT = re.compile(rf"({_NUMBER})(?:\s*(?:-|–|—|to)\s*(?:{_NUMBER}))?\s*")
_OTHER_UNITS = {
    unit: (unit, 1.0)
    for unit in ("pinch", "dash", "sprig", "stalk", "head", "jar", "handful", "stick", "strip", "leaf", "bottle", "sheet")
}
_CONVERTED = {
    "tin": ("can", 1.0), "packet": ("pack", 1.0), "dl": ("ml", 100.0), "pint": ("ml", 473.176),
    "quart": ("ml", 946.353), "fl oz": ("ml", 29.5735), "fluid ounce": ("ml", 29.5735),
}
_UNITS = {alias: (unit, 1.0) for unit, aliases in CANONICAL_UNITS.items() if unit != "each" for alias in aliases}
for _name, _value in {**_OTHER_UNITS, **_CONVERTED}.items():
    _UNITS[_name] = _value
    _UNITS[{"leaf": "leaves", "pinch": "pinches", "dash": "dashes"}.get(_name, f"{_name}s")] = _value
_UNIT = re.compile(
    rf"(?:(?:large|small|medium|heaping|heaped|level|rounded|big|good)\s+)?({'|'.join(sorted(map(re.escape, _UNITS), key=len, reverse=True))})\b\.?\s*", re.I)
_TRAILING = re.compile(r"\s+(?:to taste|to serve|as needed|for (?:\w+ )?(?:serving|garnish|frying|greasing|dusting|topping)|if desired)\b.*", re.I)


def _to_number(text: str) -> float | None:
    total = 0.0
    for part in text.split():
        top, _, bottom = part.partition("/")
        if bottom and int(bottom) == 0:
            return None
        total += float(top) / int(bottom) if bottom else float(top)
    return total or None


def read_line(text: str) -> tuple[float | None, str | None, str]:
    """Amount, unit and ingredient name of a line like "1 1/2 cups rice, rinsed"."""
    for symbol, fraction in _FRACTIONS.items():
        text = text.replace(symbol, f" {fraction}")
    rest = text.replace("⁄", "/").replace("*", "")
    while (shorter := re.sub(r"\([^()]*\)", " ", rest)) != rest:  # brackets inside brackets
        rest = shorter
    rest = re.sub(r"[()]", " ", rest)
    rest = re.sub(r"^[^\w.]+", "", re.sub(r"\s+", " ", rest)).strip()
    # "a pinch of salt", but not "a la carte".
    rest = re.sub(rf"^an? (?={_UNIT.pattern})", "1 ", rest, flags=re.I)

    quantity = unit = None
    amount = _AMOUNT.match(rest)
    if amount:
        quantity = _to_number(amount.group(1))
        rest = rest[amount.end():]
        unit_match = _UNIT.match(rest)
        unit, factor = _UNITS[unit_match.group(1).lower()] if unit_match else ("each", 1.0)
        rest = rest[unit_match.end():] if unit_match else rest
        if quantity is None:
            unit = None
        else:
            quantity = round(quantity * factor, 3)
            unit = normalize_unit(unit)
        # The same amount again in other units: "1 lb / 500g beef".
        rest = re.sub(rf"^/\s*(?:{_NUMBER})\s*{_UNIT.pattern}", "", rest, flags=re.I)
        # "3 15oz. cans" counts cans, and "400g can" is already weighed.
        sized = re.match(r"(?:\d[\d.]*[\s-]?(?:oz|ounces?|g|ml)\.?\s*)?(?:cans?|tins?)\s+", rest, re.I)
        if sized and quantity is not None:
            rest = rest[sized.end():]
            unit = "can" if unit == "each" else unit
            if canonical(rest) == "tomato":
                rest = "canned tomato"
        if unit == "each" and re.match(r"garlic cloves?\b", rest, re.I):
            unit = "clove"
    rest = re.sub(r"^of\s+", "", rest.split(" / ")[0], flags=re.I)
    return quantity, unit, canonical(_TRAILING.sub("", rest))


def draft_line(text: str) -> DraftLine:
    quantity, unit, name = read_line(text)
    unclear = (
        not re.search(r"[^\W\d_]{2}", name)
        or len(name.split()) > 5
        or text.rstrip().endswith(":")
        # There was a number, but not where an amount should be.
        or (quantity is None and bool(re.search(r"[\d½¼¾⅓⅔]", re.sub(r"\([^)]*\)", "", text))))
    )
    return DraftLine(text=text, quantity=quantity, unit=unit, name=name, unclear=unclear)


def _plain(value, limit: int = 2000) -> str:
    if not isinstance(value, str):
        return ""
    # Unescaped twice, since sites escape inside JSON too, then tags go.
    text = re.sub(r"<(script|style)\b.*?</\1\s*>", " ", html.unescape(html.unescape(value)), flags=re.I | re.S)
    text = re.sub(r"<[^>]*>", "", text).replace("<", "")
    return re.sub(r"\s+", " ", text).strip()[:limit]


class _Scripts(HTMLParser):
    def __init__(self):
        super().__init__()
        self.found: list[str] = []
        self._inside = False

    def handle_starttag(self, tag, attrs):
        if tag == "script":
            self._inside = (dict(attrs).get("type") or "").split(";")[0].strip().lower() == "application/ld+json"
            if self._inside:
                self.found.append("")

    def handle_endtag(self, tag):
        if tag == "script":
            self._inside = False

    def handle_data(self, data):
        if self._inside:
            self.found[-1] += data


def _find_recipe(data) -> dict | None:
    queue = [data]
    while queue:
        item = queue.pop(0)
        if isinstance(item, list):
            queue.extend(item)
        elif isinstance(item, dict):
            types = item.get("@type")
            types = types if isinstance(types, list) else [types]
            if any(isinstance(t, str) and t.rsplit("/", 1)[-1] == "Recipe" for t in types):
                return item
            queue.extend(value for value in item.values() if isinstance(value, (dict, list)))
    return None


def _steps(value) -> list[str]:
    if isinstance(value, str):
        parts = re.split(r"\n|<br\s*/?>|</p>|</li>", html.unescape(value), flags=re.I)
        return [text for text in map(_plain, parts) if text]
    if isinstance(value, list):
        return [step for item in value for step in _steps(item)]
    if isinstance(value, dict):
        if value.get("itemListElement"):
            return _steps(value["itemListElement"])
        text = _plain(value.get("text")) or _plain(value.get("name"))
        return [text] if text else []
    return []


def _servings(value) -> int | None:
    for item in value if isinstance(value, list) else [value]:
        match = re.search(r"\d+", str(item)) if isinstance(item, (str, int, float)) else None
        if match and 1 <= int(match.group()) <= 100:
            return int(match.group())
    return None


def _minutes(value) -> int | None:
    match = re.fullmatch(r"P(?:(\d+)D)?(?:T(?:(\d+)H)?(?:(\d+)M)?(?:[\d.]+S)?)?", value.strip()) if isinstance(value, str) else None
    if not match:
        return None
    days, hours, minutes = (int(part or 0) for part in match.groups())
    return days * 1440 + hours * 60 + minutes or None


def _nutrient(value) -> float | None:
    match = re.search(r"\d+(?:\.\d+)?", str(value).replace(",", "")) if isinstance(value, (str, int, float)) else None
    return float(match.group()) if match else None


def read_recipe(page: str, url: str) -> Draft | None:
    scripts = _Scripts()
    scripts.feed(page)
    recipe = None
    for text in scripts.found:
        try:
            recipe = _find_recipe(json.loads(text, strict=False))
        except (ValueError, RecursionError):
            continue
        if recipe:
            break
    if not recipe:
        return None

    lines = recipe.get("recipeIngredient") or recipe.get("ingredients") or []
    lines = [text for text in map(_plain, lines if isinstance(lines, list) else [lines]) if text][:MAX_LINES]
    name = _plain(recipe.get("name"), 200)
    if not name and not lines:
        return None
    nutrition = recipe.get("nutrition")
    nutrition = nutrition if isinstance(nutrition, dict) else {}
    return Draft(
        name=name,
        servings=_servings(recipe.get("recipeYield")),
        minutes=_minutes(recipe.get("totalTime"))
        or (_minutes(recipe.get("prepTime")) or 0) + (_minutes(recipe.get("cookTime")) or 0)
        or None,
        ingredients=[draft_line(text) for text in lines],
        steps=_steps(recipe.get("recipeInstructions"))[:MAX_LINES],
        calories=_nutrient(nutrition.get("calories")),
        protein=_nutrient(nutrition.get("proteinContent")),
        fat=_nutrient(nutrition.get("fatContent")),
        carbs=_nutrient(nutrition.get("carbohydrateContent")),
        source_url=url,
        source_name=(urlsplit(url).hostname or "").removeprefix("www."),
    )
