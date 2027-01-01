"""What a kitchen always has. It is never missing, not part of a match, and cooking leaves it alone."""

from dataclasses import dataclass

from app.ingredient_rules import BASICS, HERBS_AND_SPICES, MORE_BASICS, SEASONINGS, WATER
from app.matching import basic_of, canonical, covers, normalize_ingredient_name, seasoning_of
from app.models import Household

MOST = 100  # basics a kitchen can turn on


@dataclass(frozen=True)
class Basics:
    groups: frozenset[str]  # keys of BASICS that are on
    names: frozenset[str]  # canonical names that the others cover

    def include(self, key: str) -> bool:
        group = basic_of(key)
        if group in self.groups or key in self.names:
            return True
        seasoning = seasoning_of(key)
        # "Spices" alone names nothing anyone could go and buy.
        return seasoning in self.names if seasoning else group == HERBS_AND_SPICES


def _turned_on(household: Household) -> list[str]:
    return list(BASICS) if household.basics is None else household.basics


def read_basics(household: Household) -> Basics:
    on = _turned_on(household)
    others = [name for name in on if name not in BASICS]
    return Basics(
        frozenset([WATER, *(name for name in on if name in BASICS)]),
        frozenset().union(*(covers(canonical(name)) for name in others)),
    )


def list_basics(household: Household) -> list[tuple[str, bool]]:
    """The usual ones, the ones we offer, and whatever else this kitchen turned on. Seasonings have their own list."""
    on = _turned_on(household)
    return [
        (name, name in on) for name in dict.fromkeys([*BASICS, *MORE_BASICS, *on])
        if name != HERBS_AND_SPICES and name not in SEASONINGS]


def list_seasonings(household: Household, stock: frozenset[str] = frozenset()) -> list[tuple[str, bool]]:
    """"All of them" first, which is on until a kitchen picks its own. Those among the groceries count."""
    on = _turned_on(household)
    everything = HERBS_AND_SPICES in on
    return [
        (HERBS_AND_SPICES, everything),
        *((name, not everything and (name in on or name in stock)) for name in SEASONINGS)]


def set_seasoning(household: Household, name: str, on: bool) -> None:
    """Picking one means the kitchen no longer has them all, and the other way round. Does not commit."""
    if name == HERBS_AND_SPICES:
        kept = [basic for basic in _turned_on(household) if basic not in SEASONINGS]
    else:
        name = seasoning_of(canonical(name))
        if name is None:
            raise ValueError("That isn't a seasoning we know. Add it to your basics instead.")
        kept = [basic for basic in _turned_on(household) if basic != HERBS_AND_SPICES]
    kept = [basic for basic in kept if basic != name]
    household.basics = [*kept, name] if on else kept


def set_basic(household: Household, name: str, on: bool) -> None:
    """Does not commit."""
    if name not in BASICS and (seasoning := seasoning_of(canonical(name))):
        # "All of them" already has it.
        if not (on and HERBS_AND_SPICES in _turned_on(household)):
            set_seasoning(household, seasoning, on)
        return
    if name not in BASICS:
        # "Salt" is already in "salt and pepper".
        name = basic_of(canonical(name)) or normalize_ingredient_name(name)
    if not name:
        raise ValueError("This needs a name")
    if name == WATER:
        return
    others = [basic for basic in _turned_on(household) if basic != name]
    if on and len(others) >= MOST:
        raise ValueError("That's a lot of basics. Turn one off first.")
    household.basics = [*others, name] if on else others
