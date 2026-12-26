from datetime import datetime

from sqlalchemy.orm import Session, joinedload

from app.basics import read_basics
from app.matching import canonical
from app.models import Household, InventoryItem, MealPlanEntry
from app.stock import EMPTY, Need, allocate, put_in


def deduct_stock(db: Session, entry: MealPlanEntry) -> tuple[list[dict], list[str]]:
    """Take a cooked meal's ingredients out of inventory, oldest stock first. Does not commit.

    Returns what was taken, in each row's own unit, and the ingredients to check by hand:
    those that ran short while there was also stock in a unit that can't be converted.
    """
    basics = read_basics(db.get(Household, entry.household_id))
    scale = entry.servings / entry.recipe.servings
    needs = [
        Need(ri.ingredient.name, None if ri.quantity is None else ri.quantity * scale, ri.unit)
        for ri in entry.recipe.ingredients if not basics.include(canonical(ri.ingredient.name))
    ]
    rows = (
        db.query(InventoryItem)
        .options(joinedload(InventoryItem.ingredient))
        .filter_by(household_id=entry.household_id)
        .order_by(InventoryItem.added_date, InventoryItem.id)
        .all()
    )
    deductions: list[dict] = []
    check: list[str] = []
    for allocation in allocate(rows, needs):
        for row, taken in allocation.taken:
            deductions.append({
                "ingredient_id": row.ingredient_id,
                "unit": row.unit,
                "quantity": taken,
                "added_date": row.added_date.isoformat() if row.added_date else None,
            })
            row.quantity -= taken
            if row.quantity < EMPTY:
                db.delete(row)
        name = allocation.need.name
        if allocation.short and allocation.unconvertible and name not in check:
            check.append(name)
    db.flush()

    return deductions, check


def restore_stock(db: Session, entry: MealPlanEntry) -> None:
    """Put back exactly what deduct_stock recorded, on top of whatever is there now. Does not commit."""
    for taken in entry.cooked_deductions or []:
        added = taken["added_date"]
        put_in(
            db, entry.household_id, taken["ingredient_id"], taken["quantity"], taken["unit"],
            datetime.fromisoformat(added) if added else None)
