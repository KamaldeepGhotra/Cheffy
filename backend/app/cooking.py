from datetime import datetime

from sqlalchemy.orm import Session

from app.models import InventoryItem, MealPlanEntry
from app.units import ENOUGH, from_base, to_base

# Below this a row is empty; what is left is float noise.
EMPTY = 1e-6


def deduct_stock(db: Session, entry: MealPlanEntry) -> tuple[list[dict], list[str]]:
    """Take a cooked meal's ingredients out of inventory, oldest stock first. Does not commit.

    Returns what was taken, in each row's own unit, and the ingredients to check by hand:
    those that ran short while there was also stock in a unit that can't be converted.
    """
    scale = entry.servings / entry.recipe.servings
    deductions: list[dict] = []
    check: list[str] = []

    for ri in entry.recipe.ingredients:
        kind, needed = to_base(ri.quantity * scale, ri.unit)
        remaining = needed
        # Too little to matter, the same margin the grocery list allows.
        margin = needed * (1 - ENOUGH)
        rows = (
            db.query(InventoryItem)
            .filter_by(household_id=entry.household_id, ingredient_id=ri.ingredient_id)
            .order_by(InventoryItem.added_date, InventoryItem.id)
            .all()
        )
        uncomparable = False
        for row in rows:
            row_kind, available = to_base(row.quantity, row.unit)
            if row_kind != kind:
                uncomparable = True
                continue
            if remaining <= EMPTY:
                continue
            # Emptying a row takes its stored quantity, so undo restores it without rounding.
            # A sliver left behind would show as "0 lb", so it goes too.
            taken = row.quantity if available - remaining <= margin else from_base(remaining, row.unit)
            remaining -= min(available, remaining)
            deductions.append({
                "ingredient_id": row.ingredient_id,
                "unit": row.unit,
                "quantity": taken,
                "added_date": row.added_date.isoformat() if row.added_date else None,
            })
            row.quantity -= taken
            if row.quantity < EMPTY:
                db.delete(row)
        # The session does not autoflush, and a recipe can list one ingredient twice.
        db.flush()
        if remaining > margin and uncomparable and ri.ingredient.name not in check:
            check.append(ri.ingredient.name)

    return deductions, check


def restore_stock(db: Session, entry: MealPlanEntry) -> None:
    """Put back exactly what deduct_stock recorded, on top of whatever is there now. Does not commit."""
    for taken in entry.cooked_deductions or []:
        row = (
            db.query(InventoryItem)
            .filter_by(household_id=entry.household_id, ingredient_id=taken["ingredient_id"], unit=taken["unit"])
            .first()
        )
        if row:
            row.quantity = round(row.quantity + taken["quantity"], 6)
        else:
            added = taken["added_date"]
            db.add(InventoryItem(
                household_id=entry.household_id,
                ingredient_id=taken["ingredient_id"],
                unit=taken["unit"],
                quantity=taken["quantity"],
                added_date=datetime.fromisoformat(added) if added else None,
            ))
        db.flush()
