"""What a kitchen always has. It is never missing, not part of a match, and cooking leaves it alone."""

from dataclasses import dataclass

from app.ingredient_rules import BASICS, MORE_BASICS, WATER
from app.matching import basic_of, canonical, covers, normalize_ingredient_name
from app.models import Household

MOST = 100  # basics a kitchen can turn on


@dataclass(frozen=True)
class Basics:
    groups: frozenset[str]  # keys of BASICS that are on
    names: frozenset[str]  # canonical names that the others cover

    def include(self, key: str) -> bool:
        return basic_of(key) in self.groups or key in self.names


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
    """The usual ones, the ones we offer, and whatever else this kitchen turned on."""
    on = _turned_on(household)
    return [(name, name in on) for name in dict.fromkeys([*BASICS, *MORE_BASICS, *on])]


def set_basic(household: Household, name: str, on: bool) -> None:
    """Does not commit."""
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
