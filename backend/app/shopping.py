"""The shopping list: what people typed and what recipes were missing. The plan's needs are worked out."""

import re

from sqlalchemy.orm import Session

from app.matching import canonical, known_ingredients, normalize_ingredient_name, rank_by_name
from app.models import Ingredient, InventoryItem, Recipe, RecipeIngredient, ShoppingItem
from app.stock import EMPTY, put_in

# Recipes ask for these too, but nobody keeps them as food.
_NOT_FOOD = re.compile(r"\b(?:towel|toothpick|skewer|paper|newspaper|foil)$")


def put_on_list(
    db: Session, household_id: int, name: str, quantity: float | None, unit: str | None, recipes: list[str] = []
) -> None:
    """Add to what is there: one row per thing and unit. Does not commit.

    A recipe that is already noted on the row isn't counted twice.
    """
    key = canonical(name) or name.lower()
    rows = [
        row for row in db.query(ShoppingItem).filter_by(household_id=household_id).order_by(ShoppingItem.id)
        if (canonical(row.name) or row.name.lower()) == key
    ]
    if quantity is None:
        unit = None
        same = rows[0] if rows else None
    else:
        same = next((row for row in rows if row.quantity is None or row.unit == unit), None)
    if same is None:
        db.add(ShoppingItem(household_id=household_id, name=name, quantity=quantity, unit=unit, recipes=recipes))
    else:
        new = [recipe for recipe in recipes if recipe not in same.recipes]
        if quantity is not None and (new or not recipes):
            same.quantity = round((same.quantity or 0) + quantity, 6)
            same.unit = unit
        same.recipes = [*same.recipes, *new]
    db.flush()


def find_food(db: Session, name: str, household_id: int) -> Ingredient | None:
    """The ingredient this is, or None for things like paper towels."""
    normalized = normalize_ingredient_name(name)
    if not normalized or _NOT_FOOD.search(normalized):
        return None
    in_library = (
        db.query(Ingredient)
        .join(RecipeIngredient, RecipeIngredient.ingredient_id == Ingredient.id)
        .join(Recipe, RecipeIngredient.recipe_id == Recipe.id)
        .filter(Ingredient.name == normalized, Recipe.household_id.is_(None))
        .first()
    )
    if in_library:
        return in_library
    [(best, score)] = rank_by_name(known_ingredients(db, household_id), name)[:1] or [(None, 0)]
    return best if score >= 90 else None


def move_to_groceries(
    db: Session, household_id: int, ingredient: Ingredient, quantity: float | None, unit: str | None
) -> tuple[InventoryItem, str]:
    """Returns the row and what it was before: "new", "unknown" or "amount". Does not commit."""
    unknown = db.query(InventoryItem).filter_by(
        household_id=household_id, ingredient_id=ingredient.id, quantity=None).first()
    item, new = put_in(db, household_id, ingredient.id, quantity, unit)
    return item, "new" if new else "unknown" if unknown else "amount"


def take_back(db: Session, item: InventoryItem, added: float | None, was: str) -> None:
    """Undo move_to_groceries on whatever is there now. Does not commit."""
    if added is not None and item.quantity is not None:
        item.quantity = round(item.quantity - added, 6)
        if item.quantity > EMPTY:
            return
        if was == "unknown":
            item.quantity = item.unit = None
        else:
            db.delete(item)
    elif added is None and was == "new":
        db.delete(item)
