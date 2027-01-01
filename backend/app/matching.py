import re
from collections.abc import Iterable
from functools import lru_cache

from rapidfuzz import fuzz
from sqlalchemy import func, or_, text
from sqlalchemy.orm import Query, Session
from app.ingredient_rules import (
    ALIASES,
    BASICS,
    DRIED_HERBS,
    FAMILIES,
    GIVES,
    HERBS_AND_SPICES,
    NAMED_CHEESES,
    QUALIFIERS,
    SEASONINGS,
    SPELLINGS,
    SPICES,
    WATER,
)
from app.models import Ingredient, InventoryItem, Recipe, RecipeIngredient

# Everything after the first of these is prep or packaging detail, not the ingredient.
_CUT_AT = re.compile(r",|\(| - | or ")

# Prep participles and size words. "fresh", "dried", "frozen", "canned", "ground", "whole",
# "white" and "brown" are deliberately absent: they change what you buy.
_STOPLIST = frozenset(
    "diced minced chopped sliced cubed shredded grated crushed peeled beaten melted softened "
    "thawed boneless skinless trimmed halved quartered drained rinsed cooked cold warm raw ripe "
    "large medium small extra-large".split()
)

_SINGULAR_EXCEPTIONS = frozenset({"hummus", "asparagus", "couscous", "molasses"})


_IRREGULAR = {"leaves": "leaf", "halves": "half", "loaves": "loaf"}


def _singularize(word: str) -> str:
    if word in _IRREGULAR:
        return _IRREGULAR[word]
    if word in _SINGULAR_EXCEPTIONS or word.endswith(("ss", "us")):
        return word
    if word.endswith("ies"):
        return word[:-3] + "y"
    if word.endswith("oes"):
        return word[:-3] + "o"
    if word.endswith(("ches", "shes", "sses", "xes")):
        return word[:-2]
    if word.endswith("s"):
        return word[:-1]
    return word


_BRACKETS = re.compile(r"\([^()]*\)")


def _only_describes(words: list[str]) -> bool:
    return all(word in _STOPLIST or word in QUALIFIERS for word in words)


# The flakes, not a pepper that was crushed.
_PEPPER_FLAKES = re.compile(r"\bcrushed red peppers?\b(?! ?(?:flake|corn))")


def normalize_ingredient_name(raw: str) -> str:
    text = _PEPPER_FLAKES.sub("red pepper flakes", raw.lower())
    segments = [segment.split() for segment in _CUT_AT.split(text) if segment.strip()]
    # First non-blank segment, so a leading "(" or "," does not empty the name.
    words = segments[0] if segments else []
    if _only_describes(words):
        # "Boneless, skinless chicken breasts": the food comes after the comma or the brackets.
        segments = [segment.split() for segment in _CUT_AT.split(_BRACKETS.sub(" ", text))]
        words = next((segment for segment in segments if segment and not _only_describes(segment)), words)
    # A name made only of stoplist words ("large") is kept rather than emptied.
    kept = [word for word in words if word not in _STOPLIST] or words
    if kept:
        kept[-1] = _singularize(kept[-1])
    return " ".join(kept)


_MINCED_MEAT = re.compile(r"\bminced (beef|pork|lamb|chicken|turkey|meat)\b")
_TEMPERATURE = re.compile(r"\b(?:hot|warm|lukewarm|boiling|ice|iced|ice-cold|tap|filtered) (?=water\b)")

_HYPHENATED_PREP = re.compile(r"\b(?:freshly|finely|coarsely|roughly|thinly|store|hard|soft)-[a-z]+ ")

# Amounts and remarks that were read as part of the name: "a little butter", "pasta of your choice".
_MEASURE = (
    "tblsp|tbsp|tsp|table ?spoon|teaspoon|soupspoon|spoon|spoonful|squeeze|squirt|dab|pat|sliver|slug|thumb|twig|sprig|"
    "strand|stalk|bowl|amount|part"
)
_LEADING = re.compile(rf"^(?:(?:and|any kind of|a little|a|an|the|of|as much|(?:{_MEASURE})s?(?: of)?) )+(?=[a-z])")
_TRAILING = re.compile(r" of (?:your |personal )*choice$| with(?:out)? (?:\w+ )?(?:leaf|leaves|skin|stems?|tails?|tops?)$|[.~]+$")
_PART = re.compile(rf"\b(broccoli|cauliflower) floret$|\b({'|'.join(sorted(DRIED_HERBS))}) (?:leaf|sprig|stalk)$")

_FAMILY_OF = {kind: general for general, kinds in FAMILIES.items() for kind in kinds}


@lru_cache(maxsize=20_000)
def canonical(name: str) -> str:
    """The name two ingredients share when they are the same thing to a cook."""
    # "Minced" is normally prep, but minced beef is a different product from beef.
    text = _MINCED_MEAT.sub(r"ground \1", name.lower())
    text = _TRAILING.sub("", _LEADING.sub("", text.strip()))
    text = _TEMPERATURE.sub("", text)
    text = _HYPHENATED_PREP.sub("", text)
    words = normalize_ingredient_name(text).split()
    words = [word for word in words if word not in QUALIFIERS] or words
    words = " ".join(SPELLINGS.get(word, word) for word in words).split()
    if len(words) > 1 and words[-1] == "cheese" and (words[-2] in NAMED_CHEESES or words[-2] == "reggiano"):
        words.pop()
    if words and words[0] in FAMILIES["pasta"] and words[1:] in (["pasta"], ["noodle"], ["egg", "noodle"]):
        words = words[:1]
    if len(words) == 2 and words[1] == "powder" and words[0] in SPICES:
        words = ["ground", words[0]]
    key = _PART.sub(lambda match: match[1] or match[2], " ".join(words))
    return ALIASES.get(key, key)


@lru_cache(maxsize=20_000)
def covers(stock_key: str) -> frozenset[str]:
    """Every canonical name that having `stock_key` takes care of, itself included."""
    if not stock_key:
        return frozenset()
    covered = {stock_key, *FAMILIES.get(stock_key, []), *GIVES.get(stock_key, [])}
    if stock_key in _FAMILY_OF:
        covered.add(_FAMILY_OF[stock_key])
    return frozenset(covered)


def satisfies(stock: str, needed: str) -> bool:
    return canonical(needed) in covers(canonical(stock))


_BASIC_OF = {key: basic for basic, keys in BASICS.items() for key in keys} | dict.fromkeys((WATER, "ice"), WATER)


_SEASONING_OF = {key: name for name, keys in SEASONINGS.items() for key in (name, *keys)}
_JAR = re.compile(r"^(?:(?:ground|dried|dry|whole|powdered) )+")


@lru_cache(maxsize=20_000)
def seasoning_of(key: str) -> str | None:
    """Which seasoning a canonical name is: "cumin" for "ground cumin seed". Fresh herbs are none."""
    rest = _JAR.sub("", key)
    dried = key if rest == key or key.startswith("whole ") else f"dried {rest}"
    for name in (key, dried, f"ground {rest}" if rest != key else key, rest, rest.removesuffix(" powder")):
        if name in _SEASONING_OF:
            return _SEASONING_OF[name]
    return None


@lru_cache(maxsize=20_000)
def basic_of(key: str) -> str | None:
    """Which basic a canonical name belongs to: "salt and pepper", or "water" for what is always there."""
    if key in SPICES or seasoning_of(key):
        return HERBS_AND_SPICES
    if key in _BASIC_OF:
        return _BASIC_OF[key]
    first, _, rest = key.partition(" ")
    if first in ("ground", "dried", "dry"):
        return HERBS_AND_SPICES if rest in SPICES or rest in DRIED_HERBS else _BASIC_OF.get(rest)
    return None


def is_staple(name: str) -> bool:
    """Whether most kitchens have it. For building the library; the app asks each kitchen's own basics."""
    key = canonical(name)
    return key == "olive oil" or basic_of(key) is not None


def related(stock_names: list[str], needed: str) -> list[str]:
    """Other kinds of the same thing on hand, like thighs when a recipe wants breasts."""
    family = _FAMILY_OF.get(canonical(needed))
    if family is None:
        return []
    return [name for name in stock_names if _FAMILY_OF.get(canonical(name)) == family and not satisfies(name, needed)]


def _normalize(name: str) -> str:
    return normalize_ingredient_name(name)


def rank_by_name(candidates: Iterable[Ingredient], name: str) -> list[tuple[Ingredient, float]]:
    normalized = _normalize(name)
    scored = [
        (candidate, fuzz.token_sort_ratio(normalized, _normalize(candidate.name)))
        for candidate in candidates
    ]
    scored.sort(key=lambda pair: pair[1], reverse=True)
    return scored


# An ingredient in fewer library recipes than this is too odd to suggest while someone types.
COMMON = 5


def known_ingredients(db: Session, household_id: int) -> Query:
    """The names a kitchen may be offered: common ones from the library, and its own.

    Every kitchen shares the ingredients table, so the rest are words strangers typed.
    """
    common = (
        db.query(RecipeIngredient.ingredient_id)
        .join(Recipe, RecipeIngredient.recipe_id == Recipe.id)
        .filter(Recipe.household_id.is_(None))
        .group_by(RecipeIngredient.ingredient_id)
        .having(func.count() >= COMMON)
    )
    in_stock = db.query(InventoryItem.ingredient_id).filter_by(household_id=household_id)
    in_recipes = (
        db.query(RecipeIngredient.ingredient_id)
        .join(Recipe, RecipeIngredient.recipe_id == Recipe.id)
        .filter(Recipe.household_id == household_id)
    )
    return db.query(Ingredient).filter(
        or_(Ingredient.id.in_(common), Ingredient.id.in_(in_stock), Ingredient.id.in_(in_recipes)))


def find_ingredient_matches(
    db: Session, name: str, household_id: int, limit: int = 5
) -> list[tuple[Ingredient, float]]:
    return rank_by_name(known_ingredients(db, household_id), name)[:limit]


def suggest_ingredients(db: Session, typed: str, household_id: int, limit: int) -> list[Ingredient]:
    """Names for someone who is still typing: those that start that way first, common ones before rare."""
    wanted = " ".join(typed.lower().split())
    if not wanted:
        return []
    uses = dict(
        db.query(RecipeIngredient.ingredient_id, func.count())
        .join(Recipe, RecipeIngredient.recipe_id == Recipe.id)
        .filter(Recipe.household_id.is_(None))
        .group_by(RecipeIngredient.ingredient_id)
    )
    known = known_ingredients(db, household_id).all()
    starts, inside = [], []
    for ingredient in known:
        if ingredient.name.startswith(wanted):
            starts.append(ingredient)
        elif f" {wanted}" in ingredient.name:
            inside.append(ingredient)
    for group in (starts, inside):
        group.sort(key=lambda ingredient: (-uses.get(ingredient.id, 0), ingredient.name))
    # Nothing contains it, so it is probably a typo.
    found = starts + inside or [match for match, score in rank_by_name(known, typed) if score >= 60]

    # "Fresh parsley" is no use next to "parsley".
    different: dict[str, Ingredient] = {}
    for ingredient in found:
        different.setdefault(canonical(ingredient.name), ingredient)
    return list(different.values())[:limit]


def resolve_or_create_ingredient(
    db: Session,
    name: str,
    household_id: int,
    category: str | None = None,
    default_unit: str | None = None,
    threshold: float = 90.0,
) -> Ingredient:
    normalized = _normalize(name)
    if not normalized:
        raise ValueError("ingredient name is empty")

    exact = db.query(Ingredient).filter_by(name=normalized).first()
    if exact:
        return exact

    # Catches typos. Only for names not known yet, so a real one never merges into a lookalike.
    matches = find_ingredient_matches(db, name, household_id, limit=1)

    if matches and matches[0][1] >= threshold:
        return matches[0][0]

    # Another kitchen may be adding the same name right now. Whoever is second uses the first's row.
    db.execute(
        text(
            "INSERT INTO ingredients (name, category, default_unit) VALUES (:name, :category, :default_unit) "
            "ON CONFLICT (name) DO NOTHING"
        ),
        {"name": normalized, "category": category, "default_unit": default_unit},
    )
    return db.query(Ingredient).filter_by(name=normalized).one()
