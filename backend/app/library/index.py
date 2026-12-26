"""Rank and search recipes against a kitchen.

The shared library is kept in memory in the few fields that needs, and read once: it only
changes when a new version is deployed. A kitchen's own recipes are read on every request.
"""

import json
import random
import re
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path

from sqlalchemy.orm import Session

from app.basics import Basics, read_basics
from app.matching import canonical, covers, normalize_ingredient_name
from app.models import Household, Ingredient, InventoryItem, Recipe, RecipeIngredient

HIGH_PROTEIN = 25  # grams a serving, at least
LOWER_CALORIE = 500  # a serving, at most
NEARLY = 60  # percent of a recipe's ingredients on hand, at least

# Library recipes for nearly the same dish, by key. Checked by hand: see tools/library/README.md.
_DISH_OF = {
    key: keys[0]
    for keys in json.loads(Path(__file__).with_name("similar.json").read_text(encoding="utf-8"))
    for key in keys
}


@dataclass(frozen=True, slots=True)
class Entry:
    id: int
    name: str
    household_id: int | None
    copied_from_id: int | None
    kind: str
    minutes: int | None
    servings: int
    servings_estimated: bool
    calories: float | None
    protein: float | None
    ingredients: tuple[tuple[str, str], ...]  # (canonical, shown) names
    title_words: tuple[str, ...]
    words: tuple[str, ...]  # title and ingredients
    dish: str | None  # the same for recipes that are nearly the same dish


def percent(needed: int, missing: int) -> int:
    """How much of a recipe is on hand. Amounts don't count, and 100 always means everything."""
    return 100 * (needed - missing) // needed if needed else 100


@dataclass(frozen=True, slots=True)
class Match:
    entry: Entry
    needed: int  # how many ingredients, without the kitchen's basics
    missing: tuple[str, ...]
    uses: int  # how many things from the kitchen it uses
    similar: list["Match"] = field(default_factory=list, compare=False)

    @property
    def percent(self) -> int:
        return percent(self.needed, len(self.missing))

    @property
    def order(self):
        return -self.percent, -self.uses, self.entry.name

    @property
    def group(self) -> str:
        return "ready" if self.percent == 100 else "near" if self.percent >= NEARLY else "more"


@dataclass(frozen=True)
class Kitchen:
    stock: tuple[str, ...]
    covered: tuple[frozenset[str], ...]
    on_hand: frozenset[str]
    basics: Basics

    def needed(self, ingredients: tuple[tuple[str, str], ...]) -> list[tuple[str, str]]:
        return [pair for pair in ingredients if not self.basics.include(pair[0])]

    def match(self, entry: Entry) -> Match:
        needed = self.needed(entry.ingredients)
        keys = {key for key, _ in needed}
        return Match(
            entry,
            len(needed),
            tuple(name for key, name in needed if key not in self.on_hand),
            sum(not keys.isdisjoint(covered) for covered in self.covered),
        )


def read_kitchen(db: Session, household_id: int) -> Kitchen:
    rows = (
        db.query(Ingredient.name)
        .join(InventoryItem, InventoryItem.ingredient_id == Ingredient.id)
        .filter(InventoryItem.household_id == household_id)
        .distinct()
    )
    stock = tuple(name for (name,) in rows)
    covered = tuple(covers(canonical(name)) for name in stock)
    basics = read_basics(db.get(Household, household_id))
    return Kitchen(stock, covered, frozenset().union(*covered), basics)


def _words(text: str) -> tuple[str, ...]:
    singular = (normalize_ingredient_name(word) for word in re.findall(r"[^\W_]+", text.lower()))
    # "Cookies" becomes "cooky" and "cookie" stays, so both end the same way here.
    return tuple(re.sub(r"([^aeiou])y$", r"\1ie", word) for word in singular)


def different(names) -> tuple[tuple[str, str], ...]:
    """(canonical, shown) names, with each thing once."""
    found: dict[str, str] = {}
    for name in names:
        found.setdefault(canonical(name), name)
    return tuple(found.items())


_COLUMNS = (
    Recipe.id, Recipe.name, Recipe.household_id, Recipe.copied_from_id, Recipe.kind, Recipe.minutes,
    Recipe.servings, Recipe.servings_estimated, Recipe.calories, Recipe.protein,
)


def _read(db: Session, *conditions) -> list[Entry]:
    ingredients: dict[int, list[str]] = {}
    rows = (
        db.query(RecipeIngredient.recipe_id, Ingredient.name)
        .join(Ingredient, RecipeIngredient.ingredient_id == Ingredient.id)
        .join(Recipe, RecipeIngredient.recipe_id == Recipe.id)
        .filter(*conditions)
        .order_by(RecipeIngredient.recipe_id, RecipeIngredient.position, RecipeIngredient.id)
    )
    for recipe_id, name in rows:
        ingredients.setdefault(recipe_id, []).append(name)
    entries = []
    for *row, key in db.query(*_COLUMNS, Recipe.library_key).filter(*conditions):
        names = ingredients.get(row[0], [])
        title_words = _words(row[1])
        words = dict.fromkeys(title_words)
        for name in names:
            words.update(dict.fromkeys(_words(name)))
        entries.append(Entry(*row, different(names), title_words, tuple(words), _DISH_OF.get(key)))
    return entries


_library: list[Entry] | None = None


def reset() -> None:
    global _library
    _library = None


def read_recipes(db: Session, household_id: int) -> list[Entry]:
    """Every recipe this kitchen can see. Its own version of a library recipe replaces the original."""
    global _library
    if _library is None:
        _library = _read(db, Recipe.household_id.is_(None), Recipe.hidden.is_(False))
    own = _read(db, Recipe.household_id == household_id, Recipe.hidden.is_(False))
    replaced = {entry.copied_from_id for entry in own}
    return own + [entry for entry in _library if entry.id not in replaced]


def _fold(matches: list[Match]) -> list[Match]:
    """Put recipes for nearly the same dish under the first of them."""
    first: dict[str, Match] = {}
    kept = []
    for match in matches:
        dish = match.entry.dish
        if dish in first:
            first[dish].similar.append(match)
            continue
        if dish:
            first[dish] = match
        kept.append(match)
    return kept


@dataclass(frozen=True)
class Home:
    ready: list[Match]
    near: list[Match]
    more: list[Match]
    starter: list[Match]
    mine: list[Match]


def home(db: Session, household_id: int) -> Home:
    kitchen = read_kitchen(db, household_id)
    matches = [kitchen.match(entry) for entry in read_recipes(db, household_id)]
    mine = sorted((m for m in matches if m.entry.household_id), key=lambda m: m.entry.name.lower())
    meals = [m for m in matches if m.entry.kind == "meal"]
    if not kitchen.stock:
        # A different handful each day, of recipes that say how long they take.
        choices = [m for m in meals if m.entry.minutes and not m.entry.household_id]
        starter = random.Random(date.today().toordinal()).sample(choices, min(len(choices), 12))
        return Home([], [], [], starter, mine)

    meals.sort(key=lambda m: m.order)
    groups = {name: _fold([m for m in meals if m.group == name]) for name in ("ready", "near", "more")}
    return Home(**groups, starter=[], mine=mine)


_CONNECTORS = frozenset("and or with the a an in of for".split())


def _contains(words: tuple[str, ...], wanted: list[str]) -> bool:
    # The start of a word is enough, since people search while typing.
    return all(any(word.startswith(want) for word in words) for want in wanted)


def search(
    db: Session,
    household_id: int,
    q: str = "",
    max_minutes: int | None = None,
    nutrition: tuple[str, ...] = (),
    kind: str | None = None,
    group: str | None = None,
) -> list[Match]:
    kitchen = read_kitchen(db, household_id)
    wanted = [[word for word in _words(text) if word not in _CONNECTORS] for text in dict.fromkeys((q, canonical(q)))]
    wanted = [words for words in wanted if words]

    found = []
    for entry in read_recipes(db, household_id):
        # A recipe that doesn't say can't promise to be quick or light.
        if (
            (kind and entry.kind != kind)
            or (max_minutes and not (entry.minutes and entry.minutes <= max_minutes))
            or ("high_protein" in nutrition and (entry.protein or 0) < HIGH_PROTEIN)
            or ("lower_calorie" in nutrition and not (entry.calories and entry.calories <= LOWER_CALORIE))
        ):
            continue
        in_title = any(_contains(entry.title_words, words) for words in wanted)
        if wanted and not in_title and not any(_contains(entry.words, words) for words in wanted):
            continue
        match = kitchen.match(entry)
        if group in (None, match.group):
            found.append((not in_title, match))
    found.sort(key=lambda pair: (pair[0], *pair[1].order))
    return _fold([match for _, match in found])
