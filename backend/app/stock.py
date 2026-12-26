from dataclasses import dataclass, field
from datetime import datetime

from sqlalchemy import or_
from sqlalchemy.orm import Session

from app.matching import canonical, covers
from app.models import InventoryItem
from app.units import ENOUGH, from_base, to_base

# Below this a row is empty; what is left is float noise.
EMPTY = 1e-6


@dataclass
class Need:
    name: str
    quantity: float | None  # None when the recipe gives no amount, like "parsley to serve"
    unit: str | None


@dataclass
class Allocation:
    need: Need
    # Rows to take from, with how much of each in that row's own unit.
    taken: list[tuple[InventoryItem, float]] = field(default_factory=list)
    # Still missing, in the need's unit. Zero when within the 1% that counts as enough.
    short: float = 0.0
    # Matching stock that can't be compared with the need, like a bag against cups, or whose
    # amount isn't known.
    unconvertible: list[InventoryItem] = field(default_factory=list)

    @property
    def unknown(self) -> bool:
        return any(row.quantity is None for row in self.unconvertible)


def allocate(
    rows: list[InventoryItem], needs: list[Need], left: dict[int, float] | None = None
) -> list[Allocation]:
    """Decide which stock serves which need, using rows in the order given. Changes no row.

    Stock named exactly as needed goes first, so a general "chicken" can't use up the breasts
    that another recipe asked for by name. Pass the same `left` dict to a later call to keep
    what this call promised out of it.
    """
    left = {} if left is None else left
    for row in rows:
        left.setdefault(id(row), row.quantity)

    stock_keys = [(row, canonical(row.ingredient.name)) for row in rows]
    needed_keys = [canonical(need.name) for need in needs]
    allocations = [Allocation(need) for need in needs]
    remaining = [0.0 if need.quantity is None else to_base(need.quantity, need.unit)[1] for need in needs]

    for exact in (True, False):
        for index, (allocation, key) in enumerate(zip(allocations, needed_keys)):
            need = allocation.need
            kind = None if need.quantity is None else to_base(need.quantity, need.unit)[0]
            for row, stock_key in stock_keys:
                if (stock_key == key) != exact or key not in covers(stock_key):
                    continue
                if row.quantity is None:
                    allocation.unconvertible.append(row)
                    continue
                if left[id(row)] <= EMPTY:
                    continue
                row_kind, available = to_base(left[id(row)], row.unit)
                if row_kind != kind:
                    allocation.unconvertible.append(row)
                    continue
                if remaining[index] <= EMPTY:
                    continue
                # Emptying a row takes its stored quantity, so undo restores it without rounding.
                # A sliver left behind would show as "0 lb", so it goes too.
                margin = _margin(need)
                empties = available - remaining[index] <= margin
                taken = left[id(row)] if empties else from_base(remaining[index], row.unit)
                remaining[index] -= min(available, remaining[index])
                left[id(row)] -= taken
                allocation.taken.append((row, taken))

    for allocation, amount in zip(allocations, remaining):
        if allocation.need.quantity is not None and amount > _margin(allocation.need):
            allocation.short = from_base(amount, allocation.need.unit)
    return allocations


def put_in(
    db: Session, household_id: int, ingredient_id: int, quantity: float | None, unit: str | None,
    added_date: datetime | None = None,
) -> tuple[InventoryItem, bool]:
    """Add to what is there: one row per ingredient and unit. Returns the row and whether it is new.

    An amount of None means "have it", which says nothing new about an ingredient that is there,
    and gives way as soon as someone says how much. Does not commit.
    """
    rows = db.query(InventoryItem).filter_by(household_id=household_id, ingredient_id=ingredient_id)
    if quantity is None:
        unit = None
        same = rows.first()
    else:
        same = rows.filter(or_(InventoryItem.unit == unit, InventoryItem.quantity.is_(None))).first()
    if same is None:
        same = InventoryItem(
            household_id=household_id, ingredient_id=ingredient_id, quantity=quantity, unit=unit)
        if added_date:
            same.added_date = added_date
        db.add(same)
        db.flush()
        return same, True
    if quantity is not None:
        same.quantity = round((same.quantity or 0) + quantity, 6)
        same.unit = unit
    if added_date:
        same.added_date = min(same.added_date or added_date, added_date)
    db.flush()
    return same, False


def have_only(rows: list[InventoryItem], need: Need) -> float | None:
    """How much of a need is on hand, in its unit, or None if that is enough or can't be compared."""
    if need.quantity is None:
        return None
    key = canonical(need.name)
    rows = [row for row in rows if key in covers(canonical(row.ingredient.name))]
    if any(row.quantity is None for row in rows):
        return None
    kind, wanted = to_base(need.quantity, need.unit)
    amounts = [to_base(row.quantity, row.unit) for row in rows]
    if not amounts or any(row_kind != kind for row_kind, _ in amounts):
        return None
    total = sum(amount for _, amount in amounts)
    return None if total >= wanted - _margin(need) else round(from_base(total, need.unit), 6)


def _margin(need: Need) -> float:
    """Too little to matter, in base units."""
    return to_base(need.quantity, need.unit)[1] * (1 - ENOUGH) + EMPTY
