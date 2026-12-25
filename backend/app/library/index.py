"""Rank and search recipes against a kitchen.

The shared library is kept in memory in the few fields that needs, and read once: it only
changes when a new version is deployed. A kitchen's own recipes are read on every request.
"""

import random
import re
from dataclasses import dataclass
from datetime import date

from sqlalchemy.orm import Session

from app.matching import canonical, covers, is_staple, normalize_ingredient_name
from app.models import Ingredient, InventoryItem, Recipe, RecipeIngredient

HIGH_PROTEIN = 25  # grams a serving, at least
LOWER_CALORIE = 500  # a serving, at most
SMALL_SHOP = 3  # ingredients missing, at most
SECTION_SIZE = 24


@dataclass(frozen=True, slots=True)
class Entry:
    id: int
    name: str
    household_id: str | None
    copied_from_id: int | None
    kind: str
    minutes: int | None
    servings: int
    servings_estimated: bool
    calories: float | None
    protein: float | None
    needed: tuple[tuple[str, str], ...]  # (canonical, shown) names, without staples
    title_words: tuple[str, ...]
    words: tuple[str, ...]  # title and ingredients


@dataclass(frozen=True, slots=True)
class Match:
    entry: Entry
    missing: tuple[str, ...]
    uses: int  # how many things from the kitchen it uses

    @property
    def order(self):
        return len(self.missing), -self.uses, self.entry.name


@dataclass(frozen=True)
class Kitchen:
    stock: tuple[str, ...]
    covered: tuple[frozenset[str], ...]
    on_hand: frozenset[str]

    def match(self, entry: Entry) -> Match:
        keys = {key for key, _ in entry.needed}
        return Match(
            entry,
            tuple(name for key, name in entry.needed if key not in self.on_hand),
            sum(not keys.isdisjoint(covered) for covered in self.covered),
        )


def read_kitchen(db: Session, household_id: str) -> Kitchen:
    rows = (
        db.query(Ingredient.name)
        .join(InventoryItem, InventoryItem.ingredient_id == Ingredient.id)
        .filter(InventoryItem.household_id == household_id)
        .distinct()
    )
    stock = tuple(name for (name,) in rows)
    covered = tuple(covers(canonical(name)) for name in stock)
    return Kitchen(stock, covered, frozenset().union(*covered))


def _words(text: str) -> tuple[str, ...]:
    singular = (normalize_ingredient_name(word) for word in re.findall(r"[^\W_]+", text.lower()))
    # "Cookies" becomes "cooky" and "cookie" stays, so both end the same way here.
    return tuple(re.sub(r"([^aeiou])y$", r"\1ie", word) for word in singular)


def needed(names) -> tuple[tuple[str, str], ...]:
    found: dict[str, str] = {}
    for name in names:
        if not is_staple(name):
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
    for row in db.query(*_COLUMNS).filter(*conditions):
        names = ingredients.get(row.id, [])
        title_words = _words(row.name)
        words = dict.fromkeys(title_words)
        for name in names:
            words.update(dict.fromkeys(_words(name)))
        entries.append(Entry(*row, needed(names), title_words, tuple(words)))
    return entries


_library: list[Entry] | None = None


def reset() -> None:
    global _library
    _library = None


def read_recipes(db: Session, household_id: str | None) -> list[Entry]:
    """Every recipe this kitchen can see. Its own version of a library recipe replaces the original."""
    global _library
    if _library is None:
        _library = _read(db, Recipe.household_id.is_(None), Recipe.hidden.is_(False))
    if household_id is None:
        return _library
    own = _read(db, Recipe.household_id == household_id, Recipe.hidden.is_(False))
    replaced = {entry.copied_from_id for entry in own}
    return own + [entry for entry in _library if entry.id not in replaced]


@dataclass(frozen=True)
class Home:
    cook_now: list[Match]
    small_shop: list[Match]
    starter: list[Match]
    mine: list[Match]


def home(db: Session, household_id: str) -> Home:
    kitchen = read_kitchen(db, household_id)
    matches = [kitchen.match(entry) for entry in read_recipes(db, household_id)]
    mine = sorted((m for m in matches if m.entry.household_id), key=lambda m: m.entry.name.lower())
    meals = [m for m in matches if m.entry.kind == "meal"]
    if not kitchen.stock:
        # A different handful each day, of recipes that say how long they take.
        choices = [m for m in meals if m.entry.minutes and not m.entry.household_id]
        starter = random.Random(date.today().toordinal()).sample(choices, min(len(choices), 12))
        return Home([], [], starter, mine)

    useful = sorted((m for m in meals if m.uses), key=lambda m: m.order)
    cook_now = [m for m in useful if not m.missing]
    small_shop = [m for m in useful if 1 <= len(m.missing) <= SMALL_SHOP]
    return Home(cook_now[:SECTION_SIZE], small_shop[:SECTION_SIZE], [], mine)


_CONNECTORS = frozenset("and or with the a an in of for".split())


def _contains(words: tuple[str, ...], wanted: list[str]) -> bool:
    # The start of a word is enough, since people search while typing.
    return all(any(word.startswith(want) for word in words) for want in wanted)


def search(
    db: Session,
    household_id: str | None,
    q: str = "",
    max_minutes: int | None = None,
    nutrition: tuple[str, ...] = (),
    kind: str | None = None,
) -> list[Match]:
    kitchen = read_kitchen(db, household_id or "")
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
        found.append((not in_title, kitchen.match(entry)))
    found.sort(key=lambda pair: (pair[0], *pair[1].order))
    return [match for _, match in found]
