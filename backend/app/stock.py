from dataclasses import dataclass, field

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
    # Matching stock that can't be compared with the need, like a bag against cups.
    unconvertible: list[InventoryItem] = field(default_factory=list)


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
                if (stock_key == key) != exact or key not in covers(stock_key) or left[id(row)] <= EMPTY:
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


def have_only(rows: list[InventoryItem], need: Need) -> float | None:
    """How much of a need is on hand, in its unit, or None if that is enough or can't be compared."""
    if need.quantity is None:
        return None
    key = canonical(need.name)
    rows = [row for row in rows if key in covers(canonical(row.ingredient.name))]
    kind, wanted = to_base(need.quantity, need.unit)
    amounts = [to_base(row.quantity, row.unit) for row in rows]
    if not amounts or any(row_kind != kind for row_kind, _ in amounts):
        return None
    total = sum(amount for _, amount in amounts)
    return None if total >= wanted - _margin(need) else round(from_base(total, need.unit), 6)


def _margin(need: Need) -> float:
    """Too little to matter, in base units."""
    return to_base(need.quantity, need.unit)[1] * (1 - ENOUGH) + EMPTY
