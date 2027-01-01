from typing import Literal
from urllib.parse import urlsplit

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session, joinedload

from app.auth import User, current_household, current_profile, current_user, locked_household
from app.db import get_db
from app.ingredient_rules import HERBS_AND_SPICES
from app.library import index
from app.limits import spend
from app.matching import basic_of, canonical, normalize_ingredient_name, related, resolve_or_create_ingredient, seasoning_of
from app.models import Household, InventoryItem, MealPlanEntry, Profile, Recipe, RecipeIngredient
from app.recipe_import import draft_line, read_line, read_recipe
from app.safe_fetch import FetchError, fetch_page
from app.schemas import (
    Draft,
    RecipeCard,
    RecipeHome,
    RecipeIngredientOut,
    RecipeKind,
    RecipeOut,
    RecipePreviewRequest,
    RecipeResults,
    RecipeSave,
)
from app.stock import Need, have_only
from app.tastes import read_tastes

router = APIRouter(prefix="/recipes", tags=["recipes"])

PAGE_SIZE = 24


def get_recipe_or_404(db: Session, recipe_id: int, household_id: int) -> Recipe:
    recipe = db.query(Recipe).filter_by(id=recipe_id).first()
    # Another kitchen's recipe looks the same as one that doesn't exist.
    if recipe is None or recipe.household_id not in (None, household_id):
        raise HTTPException(status_code=404, detail="Recipe not found")
    return recipe


def _card(match: index.Match) -> RecipeCard:
    entry = match.entry
    return RecipeCard(
        id=entry.id,
        name=entry.name,
        kind=entry.kind,
        minutes=entry.minutes,
        servings=entry.servings,
        servings_estimated=entry.servings_estimated,
        calories=entry.calories,
        protein=entry.protein,
        missing=list(match.missing),
        needed=match.needed,
        percent=match.percent,
        mine=entry.household_id is not None,
        similar=[_card(other) for other in match.similar],
    )


def _details(db: Session, recipe: Recipe, household_id: int) -> RecipeOut:
    kitchen = index.read_kitchen(db, household_id)
    names = [ri.ingredient.name for ri in recipe.ingredients]
    needed = kitchen.needed(index.different(names))
    missing = [name for key, name in needed if key not in kitchen.on_hand]
    rows = (
        db.query(InventoryItem).options(joinedload(InventoryItem.ingredient)).filter_by(household_id=household_id).all())
    ingredients = []
    for ri, name in zip(recipe.ingredients, names):
        key = canonical(name)
        seasoning = seasoning_of(key)
        basic = kitchen.basics.include(key)
        on_hand = key in kitchen.on_hand or seasoning in kitchen.on_hand
        if basic and seasoning and seasoning in kitchen.basics.names:
            basic, on_hand = False, True  # they said they have this one, rather than us assuming it
        ingredients.append(RecipeIngredientOut(
            ingredient_id=ri.ingredient_id,
            ingredient_name=name,
            quantity=ri.quantity,
            unit=ri.unit,
            raw_text=ri.raw_text,
            status="basic" if basic else "have" if on_hand else "missing",
            have_only=None if basic or seasoning else have_only(rows, Need(name, ri.quantity, ri.unit)),
            related=[] if on_hand or basic else related(list(kitchen.stock), name),
            seasoning=basic_of(key) in (HERBS_AND_SPICES, "salt and pepper"),
            swap=None if on_hand or basic or not seasoning else kitchen.swap(seasoning, names),
        ))
    return RecipeOut(
        id=recipe.id,
        name=recipe.name,
        kind=recipe.kind,
        minutes=recipe.minutes,
        servings=recipe.servings,
        servings_estimated=recipe.servings_estimated,
        calories=recipe.calories,
        protein=recipe.protein,
        fat=recipe.fat,
        carbs=recipe.carbs,
        source_name=recipe.source_name,
        source_url=recipe.source_url,
        steps=[step for step in recipe.instructions.split("\n") if step.strip()],
        ingredients=ingredients,
        missing=missing,
        missing_seasonings=kitchen.missing_seasonings(names),
        needed=len(needed),
        percent=index.percent(len(needed), len(missing)),
        mine=recipe.household_id is not None,
    )


def _page(found: list[index.Match], page: int = 1) -> RecipeResults:
    start = (page - 1) * PAGE_SIZE
    return RecipeResults(results=[_card(match) for match in found[start:start + PAGE_SIZE]], total=len(found))


@router.get("", response_model=RecipeResults)
def search_recipes(
    q: str = Query(default="", max_length=100),
    max_minutes: int | None = Query(default=None, ge=1),
    nutrition: list[Literal["high_protein", "lower_calorie"]] = Query(default=[]),
    kind: RecipeKind | None = None,
    group: Literal["for_you", "shop", "different", "more"] | None = None,
    page: int = Query(default=1, ge=1),
    profile: Profile = Depends(current_profile),
    db: Session = Depends(get_db),
):
    found = index.search(db, profile.household_id, read_tastes(profile), q, max_minutes, tuple(nutrition), kind, group)
    return _page(found, page)


@router.get("/home", response_model=RecipeHome)
def recipe_home(profile: Profile = Depends(current_profile), db: Session = Depends(get_db)):
    tastes = read_tastes(profile)
    sections = index.home(db, profile.household_id, tastes)
    return RecipeHome(
        **{name: _page(getattr(sections, name)) for name in index.GROUPS},
        **{name: [_card(match) for match in getattr(sections, name)] for name in ("starter", "mine")},
        tastes_chosen=tastes.chosen,
    )


@router.get("/{recipe_id}", response_model=RecipeOut)
def get_recipe(
    recipe_id: int,
    household: Household = Depends(current_household),
    db: Session = Depends(get_db),
):
    return _details(db, get_recipe_or_404(db, recipe_id, household.id), household.id)


NUTRIENTS = ("calories", "protein", "fat", "carbs")


# Takes the user rather than the kitchen, so no database connection waits for a slow page.
@router.post("/preview", response_model=Draft)
def preview_recipe(payload: RecipePreviewRequest, user: User = Depends(current_user)):
    if payload.url is None:
        return Draft(ingredients=[draft_line(text) for text in payload.ingredients])
    spend(
        [(f"links:{user.id}", 5 if user.is_anonymous else 20), ("links", 200)],
        "Too many links for now. Try again in an hour, or type the recipe in.",
    )
    try:
        page = fetch_page(payload.url)
    except FetchError as exc:
        raise HTTPException(status_code=422, detail=str(exc))
    draft = read_recipe(page, payload.url.strip())
    if draft is None:
        raise HTTPException(status_code=422, detail="No recipe found on that page")
    return draft


def _read_ingredients(
    db: Session, household_id: int, lines: list[str], known: list[RecipeIngredient]
) -> list[RecipeIngredient]:
    # A line nobody touched keeps how it was read before, which for the library was more careful.
    before = {ri.raw_text: ri for ri in known}
    read = {text: read_line(text) for text in lines if text not in before}
    ids = {}
    # In name order, so two kitchens adding the same new names can't each wait for the other.
    for text in sorted(read, key=lambda text: normalize_ingredient_name(read[text][2])):
        try:
            ids[text] = resolve_or_create_ingredient(db, read[text][2], household_id).id
        except ValueError:
            raise HTTPException(status_code=422, detail=f"Which ingredient is this? {text}")
    rows = []
    for position, text in enumerate(lines):
        if text in before:
            old = before[text]
            ingredient_id, quantity, unit = old.ingredient_id, old.quantity, old.unit
        else:
            ingredient_id, (quantity, unit, _) = ids[text], read[text]
        rows.append(RecipeIngredient(
            ingredient_id=ingredient_id, quantity=quantity, unit=unit, raw_text=text, position=position))
    return rows


def _fill(recipe: Recipe, payload: RecipeSave, ingredients: list[RecipeIngredient]) -> None:
    recipe.name = payload.name
    recipe.kind = payload.kind
    recipe.minutes = payload.minutes
    recipe.servings = payload.servings
    recipe.instructions = "\n".join(payload.steps)
    recipe.ingredients = ingredients


@router.post("", response_model=RecipeOut, status_code=201)
def save_recipe(
    payload: RecipeSave,
    household: Household = Depends(locked_household),
    db: Session = Depends(get_db),
):
    recipe = Recipe(household_id=household.id, source="kitchen", servings_estimated=False)
    _fill(recipe, payload, _read_ingredients(db, household.id, payload.ingredients, []))
    for name in NUTRIENTS:
        setattr(recipe, name, getattr(payload, name))
    if payload.source_url:
        recipe.source_url = payload.source_url
        recipe.source_name = urlsplit(payload.source_url).hostname.removeprefix("www.")
    db.add(recipe)
    db.commit()
    return _details(db, recipe, household.id)


# Editing a library recipe makes this kitchen its own copy and leaves the shared one alone.
@router.patch("/{recipe_id}", response_model=RecipeOut)
def edit_recipe(
    recipe_id: int,
    payload: RecipeSave,
    household: Household = Depends(locked_household),
    db: Session = Depends(get_db),
):
    original = get_recipe_or_404(db, recipe_id, household.id)
    ingredients = _read_ingredients(db, household.id, payload.ingredients, original.ingredients)
    unchanged = [ri.raw_text for ri in original.ingredients] == payload.ingredients
    # Nutrition is per serving: the same pot split differently can be worked out, a changed one can't.
    share = original.servings / payload.servings
    nutrition = {
        name: round(value * share, 1) if unchanged and (value := getattr(original, name)) is not None else None
        for name in NUTRIENTS
    }

    still_a_guess = original.servings_estimated and original.servings == payload.servings
    recipe = original
    if original.household_id is None:
        recipe = Recipe(
            household_id=household.id, source="kitchen", copied_from_id=original.id,
            source_name=original.source_name, source_url=original.source_url)
        db.add(recipe)
    _fill(recipe, payload, ingredients)
    recipe.servings_estimated = still_a_guess
    for name, value in nutrition.items():
        setattr(recipe, name, value)
    db.commit()
    return _details(db, recipe, household.id)


@router.delete("/{recipe_id}", status_code=204)
def delete_recipe(
    recipe_id: int,
    household: Household = Depends(locked_household),
    db: Session = Depends(get_db),
):
    recipe = get_recipe_or_404(db, recipe_id, household.id)
    if recipe.household_id is None:
        raise HTTPException(status_code=403, detail="Library recipes can't be deleted")
    planned = db.query(MealPlanEntry).filter_by(recipe_id=recipe.id).order_by(MealPlanEntry.week_start).first()
    if planned:
        raise HTTPException(
            status_code=409,
            detail=f"This recipe is on the meal plan for the week of {planned.week_start}. Remove it there first.",
        )
    db.delete(recipe)
    db.commit()
