"""What a person likes to eat, and which recipes suit it."""

import csv
import re
from dataclasses import dataclass
from pathlib import Path

from app.models import Profile

# What the app offers, and the cuisine or dish in library/labels.csv that each one covers.
CUISINES = {
    "American": {"American"},
    "Italian": {"Italian"},
    "Mexican": {"Mexican"},
    "Chinese": {"Chinese"},
    "Indian": {"Indian"},
    "Thai and Southeast Asian": {"Thai", "Southeast Asian"},
    "Japanese and Korean": {"Japanese", "Korean"},
    "Greek and Middle Eastern": {"Greek", "Middle Eastern"},
    "French": {"French"},
    "Spanish": {"Spanish"},
    "British and Irish": {"British and Irish"},
    "Other European": {"European"},
    "Caribbean": {"Caribbean"},
    "Latin American": {"Latin American"},
    "African": {"African"},
}
DISHES = {
    "Pasta": {"pasta"},
    "Tacos and wraps": {"tacos"},
    "Pizza": {"pizza"},
    "Burgers and sandwiches": {"sandwich"},
    "Soups and stews": {"soup", "stew"},
    "Curries": {"curry"},
    "Stir-fries": {"stir-fry"},
    "Rice dishes": {"rice"},
    "Dumplings": {"dumplings"},
    "Salads": {"salad"},
    "Chicken and meat": {"meat"},
    "Fish": {"fish"},
    "Vegetables": {"vegetables"},
    "Bakes and pies": {"bake"},
    "Eggs and breakfast": {"eggs"},
}

_PORK = "pork|porkchop|ham|bacon|pancetta|prosciutto|guanciale|chorizo|salami|pepperoni|sausage|andouille|lard|lardon|hot ?dog|frankfurter|bologna|pig|spam"
_BEEF = "beef|steak|veal|brisket|sirloin|tenderloin|chuck|oxtail|filet mignon|hamburger|short-?rib|biltong|suet|rib roast"
_SEAFOOD = (
    "fish|seafood|shellfish|salmon|tuna|cod|tilapia|trout|halibut|snapper|herring|mackerel|haddock|eel|sardine|flounder"
    "|bass|anchov(?:y|ie)|catfish|milkfish|stockfish|swordfish|scorpionfish|crayfish|crawfish|shrimp|prawn|crab|crabstick"
    "|crabmeat|lobster|clam|mussel|oyster|scallop|squid|calamari|octopus|snail|fishball|pompano|hake|mahi-mahi|dashi"
)
_OTHER_MEAT = (
    "meat|meatball|meatloaf|chicken|turkey|duck|duckling|goose|poultry|hen|pigeon|quail|lamb|mutton|goat|rabbit|venison"
    "|deer|bison|liver|kidney|tripe|gizzard|drumstick|frog|bone|gelatin|rib|sparerib"
)
AVOID = {
    "Pork": _PORK,
    "Beef": _BEEF,
    "Fish and seafood": _SEAFOOD,
    "All meat": f"{_PORK}|{_BEEF}|{_OTHER_MEAT}",
}
_AVOID = {name: re.compile(rf"\b(?:{words})(?:e?s)?\b", re.I) for name, words in AVOID.items()}
# Named after meat, but not made of it.
_NOT_MEAT = re.compile(
    r"\bkidney beans?|\bpigeon peas?|\b(?:hamburger|hot dog) buns?|\bgoat cheese|\bcoconut meat|\bmock duck"
    r"|\bsteak (?:sauce|rub|seasoning)|\b(?:duck|quail) eggs?|^.*\b(?:vegan|vegetarian|meatless|substitute)\b.*", re.I | re.M)

WELL_KNOWN = 3


@dataclass(frozen=True, slots=True)
class Label:
    cuisine: str = ""
    dish: str = ""
    known: int = 1  # 3 for dishes nearly everyone knows, 1 for those few people do
    full_meal: bool = True


def _read_labels() -> dict[str, Label]:
    with Path(__file__).with_name("library").joinpath("labels.csv").open(encoding="utf-8", newline="") as file:
        return {
            row["key"]: Label(row["cuisine"], row["dish"], int(row["known"]), row["full_meal"] == "yes")
            for row in csv.DictReader(file)
        }


# Library meals by key. Set by hand: see tools/library/README.md.
LABELS = _read_labels()
UNLABELLED = Label()
# Someone put it in their own kitchen, so it counts as a dish they know.
OWN = Label(known=WELL_KNOWN)


def contains(name: str, ingredients: list[str]) -> frozenset[str]:
    """Which things people can leave out are in a recipe. Goes by names, so it can miss some."""
    # One text, since this runs for the whole library when the server starts. Neither pattern crosses a line.
    text = _NOT_MEAT.sub("", "\n".join((name, *ingredients)))
    return frozenset(avoid for avoid, words in _AVOID.items() if words.search(text))


@dataclass(frozen=True)
class Tastes:
    chosen: bool  # False until they answered or skipped the question
    likes: frozenset[str]
    avoid: frozenset[str]

    def likes_cuisine(self, label: Label) -> bool:
        return any(label.cuisine in CUISINES[name] for name in self.likes if name in CUISINES)

    def likes_dish(self, label: Label) -> bool:
        return any(label.dish in DISHES[name] for name in self.likes if name in DISHES)

    def suit(self, label: Label) -> bool:
        """Whether to suggest a dish. Liking a cuisine lets in its less known dishes too."""
        if not label.full_meal:
            return False
        if not self.likes or label is OWN:
            return label.known == WELL_KNOWN
        return self.likes_cuisine(label) or (label.known > 1 and self.likes_dish(label))


def read_tastes(profile: Profile) -> Tastes:
    saved = profile.tastes or {}
    return Tastes(
        profile.tastes is not None,
        frozenset(saved.get("likes", ())) & (CUISINES.keys() | DISHES.keys()),
        frozenset(saved.get("avoid", ())) & AVOID.keys(),
    )
