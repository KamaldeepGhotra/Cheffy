from datetime import datetime

from sqlalchemy.orm import Session, joinedload

from app.basics import read_basics
from app.matching import canonical
from app.models import Household, InventoryItem, MealPlanEntry
from app.stock import EMPTY, Need, allocate, put_in


def _taken(row: InventoryItem, quantity: float | None) -> dict:
    return {
        "ingredient_id": row.ingredient_id,
        "unit": row.unit,
        "quantity": quantity,
        "added_date": row.added_date.isoformat() if row.added_date else None,
    }


def deduct_stock(db: Session, entry: MealPlanEntry) -> tuple[list[dict], list[InventoryItem]]:
    """Take a cooked meal's ingredients out of inventory, oldest stock first. Does not commit.

    Returns what was taken, in each row's own unit, and the rows only a person can judge: those
    without a known amount, and those in another kind of unit when the rest ran short.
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
    check: dict[int, InventoryItem] = {}
    for allocation in allocate(rows, needs):
        for row, taken in allocation.taken:
            deductions.append(_taken(row, taken))
            row.quantity -= taken
        for row in allocation.unconvertible:
            if row.quantity is None or allocation.short:
                check[row.id] = row
    for row in rows:
        if row.quantity is not None and row.quantity < EMPTY:
            db.delete(row)
            check.pop(row.id, None)
    db.flush()

    return deductions, list(check.values())


def use_up(db: Session, entry: MealPlanEntry, row: InventoryItem) -> None:
    """Remove what a cooked meal finished, so that undoing the meal brings it back. Does not commit."""
    # A new list, because a change inside the old one wouldn't be saved.
    entry.cooked_deductions = [*(entry.cooked_deductions or []), _taken(row, row.quantity)]
    db.delete(row)
    db.flush()


def restore_stock(db: Session, entry: MealPlanEntry) -> None:
    """Put back exactly what deduct_stock recorded, on top of whatever is there now. Does not commit."""
    for taken in entry.cooked_deductions or []:
        added = taken["added_date"]
        put_in(
            db, entry.household_id, taken["ingredient_id"], taken["quantity"], taken["unit"],
            datetime.fromisoformat(added) if added else None)
