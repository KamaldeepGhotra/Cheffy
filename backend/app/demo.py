"""The sample kitchen for people who try Cheffy without signing in."""

from datetime import date, datetime, timedelta, timezone

from sqlalchemy.orm import Session

from app.kitchens import create_household, delete_household
from app.matching import resolve_or_create_ingredient
from app.models import Household, InventoryItem, MealPlanEntry, Profile, Recipe

KEPT_FOR = timedelta(days=7)
CLEARED_AT_ONCE = 20  # so nobody waits long for a page because of old kitchens

STOCK = (
    ("egg", 12, "each"),
    ("milk", 2, "l"),
    ("butter", 250, "g"),
    ("cheddar cheese", 400, "g"),
    ("chicken breast", 600, "g"),
    ("bacon", 300, "g"),
    ("spaghetti", 500, "g"),
    ("rice", 1, "kg"),
    ("potato", 1.5, "kg"),
    ("onion", 4, "each"),
    ("garlic", 10, "clove"),
    ("tomato", 5, "each"),
    ("bell pepper", 2, "each"),
    ("lemon", 3, "each"),
    ("spinach", 200, "g"),
    ("parsley", 1, "bunch"),
)

# Recipes by their key in the library file, with the day each is planned for (0 is Monday).
MEALS = (
    ("public-domain-recipes:aglio-e-olio", 1),
    ("wikibooks:Southwestern_Black_Beans_and_Rice", 3),
    ("public-domain-recipes:cheesy-pasta-bake", 5),
    ("wikibooks:Chicken_Bacon_Broccoli_Alfredo_Spaghetti", None),
)


def _clear_old(db: Session) -> None:
    old = (
        db.query(Household)
        .filter(Household.is_demo, Household.created_at < datetime.now(timezone.utc) - KEPT_FOR)
        .limit(CLEARED_AT_ONCE)
        # Leaves out any that someone is using or another visitor is already clearing.
        .with_for_update(skip_locked=True)
        .all()
    )
    for household in old:
        delete_household(db, household.id)


def _week(theirs: date | None) -> date:
    """The visitor's own week if it can be one right now, since theirs may start hours before or after ours."""
    today = datetime.now(timezone.utc).date()
    monday = today - timedelta(days=today.weekday())
    return theirs if theirs and abs(theirs - monday) in (timedelta(0), timedelta(days=7)) else monday


def create_demo(db: Session, user_id: str, this_week: date | None = None) -> Profile:
    """A filled kitchen for one visitor. Does not commit."""
    _clear_old(db)
    household = create_household(db, "Demo kitchen", is_demo=True)
    profile = Profile(id=user_id, display_name="Guest", household_id=household.id)
    db.add(profile)
    db.flush()

    for name, quantity, unit in STOCK:
        ingredient = resolve_or_create_ingredient(db, name, household.id)
        db.add(InventoryItem(ingredient_id=ingredient.id, household_id=household.id, quantity=quantity, unit=unit))

    monday = _week(this_week)
    recipes = {recipe.library_key: recipe for recipe in db.query(Recipe).filter(Recipe.library_key.in_(dict(MEALS)))}
    for key, day in MEALS:
        if key in recipes:
            db.add(MealPlanEntry(
                household_id=household.id, week_start=monday, day=day, recipe_id=recipes[key].id,
                servings=recipes[key].servings, assigned_to_id=user_id))
    return profile
