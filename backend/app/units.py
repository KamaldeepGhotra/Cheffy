# Same table as frontend/src/units.js. Key is the canonical unit, value is every spelling that maps to it.
CANONICAL_UNITS: dict[str, list[str]] = {
    "lb": ["lb", "lbs", "pound", "pounds"],
    "oz": ["oz", "ounce", "ounces"],
    "g": ["g", "gram", "grams"],
    "kg": ["kg", "kilo", "kilos", "kilogram", "kilograms"],
    "cup": ["cup", "cups"],
    "tbsp": ["tbsp", "tbsps", "tablespoon", "tablespoons"],
    "tsp": ["tsp", "tsps", "teaspoon", "teaspoons"],
    "ml": ["ml", "milliliter", "milliliters", "millilitre", "millilitres"],
    "l": ["l", "liter", "liters", "litre", "litres"],
    "each": ["each", "ea", "whole"],
    "clove": ["clove", "cloves"],
    "can": ["can", "cans"],
    "bag": ["bag", "bags"],
    "box": ["box", "boxes"],
    "bunch": ["bunch", "bunches"],
    "pack": ["pack", "packs", "package", "packages"],
    "slice": ["slice", "slices"],
    "piece": ["piece", "pieces", "pc", "pcs"],
}

UNIT_VOCABULARY: list[str] = list(CANONICAL_UNITS)
DEFAULT_UNIT = "each"

_ALIAS_TO_UNIT = {alias: unit for unit, aliases in CANONICAL_UNITS.items() for alias in aliases}


def normalize_unit(raw: str | None) -> str:
    # Unlike the frontend, an unknown unit is kept as typed (lowercased) rather than
    # collapsed to "each", so a recipe's "pinch" or "leaves" stay visible in the data.
    token = (raw or "").strip().lower().rstrip(".")
    if not token:
        return DEFAULT_UNIT
    return _ALIAS_TO_UNIT.get(token, token)


# Only conversions that need no knowledge of the ingredient: cups to grams would need its density.
_FACTORS: dict[str, tuple[str, float]] = {
    "g": ("mass", 1.0),
    "kg": ("mass", 1000.0),
    "oz": ("mass", 28.349523125),
    "lb": ("mass", 453.59237),
    "ml": ("volume", 1.0),
    "l": ("volume", 1000.0),
    "tsp": ("volume", 4.92892159375),
    "tbsp": ("volume", 14.78676478125),
    "cup": ("volume", 236.5882365),
}


# Stock this close to the need counts as enough, so unit rounding never says "buy 2 g".
ENOUGH = 0.99


def to_base(quantity: float, unit: str) -> tuple[str, float]:
    """Grams or millilitres when the unit has them; otherwise the unit is its own kind."""
    unit = normalize_unit(unit)
    kind, factor = _FACTORS.get(unit, (unit, 1.0))
    return kind, quantity * factor


def from_base(amount: float, unit: str) -> float:
    unit = normalize_unit(unit)
    return amount / _FACTORS.get(unit, (unit, 1.0))[1]
