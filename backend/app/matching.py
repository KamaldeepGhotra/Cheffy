import re
from collections.abc import Iterable
from functools import lru_cache

from rapidfuzz import fuzz
from sqlalchemy.orm import Session
from app.ingredient_rules import (
    ALIASES,
    DRIED_HERBS,
    FAMILIES,
    GIVES,
    NAMED_CHEESES,
    QUALIFIERS,
    SPELLINGS,
    SPICES,
    STAPLES,
)
from app.models import Ingredient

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


def normalize_ingredient_name(raw: str) -> str:
    # First non-blank segment, so a leading "(" or "," does not empty the name.
    segments = _CUT_AT.split(raw.lower())
    words = next((segment.split() for segment in segments if segment.strip()), [])
    # A name made only of stoplist words ("large") is kept rather than emptied.
    kept = [word for word in words if word not in _STOPLIST] or words
    if kept:
        kept[-1] = _singularize(kept[-1])
    return " ".join(kept)


_MINCED_MEAT = re.compile(r"\bminced (beef|pork|lamb|chicken|turkey|meat)\b")
_TEMPERATURE = re.compile(r"\b(?:hot|warm|lukewarm|boiling|ice|iced|ice-cold|tap|filtered) (?=water\b)")

_HYPHENATED_PREP = re.compile(r"\b(?:freshly|finely|coarsely|roughly|thinly|store|hard|soft)-[a-z]+ ")

_FAMILY_OF = {kind: general for general, kinds in FAMILIES.items() for kind in kinds}


@lru_cache(maxsize=20_000)
def canonical(name: str) -> str:
    """The name two ingredients share when they are the same thing to a cook."""
    # "Minced" is normally prep, but minced beef is a different product from beef.
    text = _MINCED_MEAT.sub(r"ground \1", name.lower())
    text = _TEMPERATURE.sub("", text)
    text = _HYPHENATED_PREP.sub("", text)
    words = normalize_ingredient_name(text).split()
    words = [word for word in words if word not in QUALIFIERS] or words
    words = " ".join(SPELLINGS.get(word, word) for word in words).split()
    if len(words) > 1 and words[-1] == "cheese" and words[-2] in NAMED_CHEESES:
        words.pop()
    if len(words) == 2 and words[1] == "powder" and words[0] in SPICES:
        words = ["ground", words[0]]
    key = " ".join(words)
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


def is_staple(name: str) -> bool:
    key = canonical(name)
    if key in STAPLES or key in SPICES:
        return True
    first, _, rest = key.partition(" ")
    return first in ("ground", "dried", "dry") and (rest in SPICES or rest in DRIED_HERBS or rest in STAPLES)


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


def find_ingredient_matches(db: Session, name: str, limit: int = 5) -> list[tuple[Ingredient, float]]:
    return rank_by_name(db.query(Ingredient), name)[:limit]


def resolve_or_create_ingredient(
    db: Session,
    name: str,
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
    matches = find_ingredient_matches(db, name, limit=1)

    if matches and matches[0][1] >= threshold:
        return matches[0][0]

    new_ingredient = Ingredient(name=normalized, category=category, default_unit=default_unit)
    db.add(new_ingredient)
    db.flush()
    return new_ingredient
