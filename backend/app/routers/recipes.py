from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session

from app.db import get_db
from app.library import index
from app.matching import canonical, is_staple, related
from app.models import MealPlanEntry, Recipe
from app.schemas import RecipeCard, RecipeHome, RecipeIngredientOut, RecipeOut, RecipeResults

router = APIRouter(prefix="/recipes", tags=["recipes"])

PAGE_SIZE = 24


def get_recipe_or_404(db: Session, recipe_id: int, household_id: str) -> Recipe:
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
        uses=match.uses,
        mine=entry.household_id is not None,
    )


def _details(db: Session, recipe: Recipe, household_id: str) -> RecipeOut:
    kitchen = index.read_kitchen(db, household_id)
    names = [ri.ingredient.name for ri in recipe.ingredients]
    missing = [name for key, name in index.needed(names) if key not in kitchen.on_hand]
    ingredients = []
    for ri, name in zip(recipe.ingredients, names):
        on_hand = canonical(name) in kitchen.on_hand
        ingredients.append(RecipeIngredientOut(
            ingredient_id=ri.ingredient_id,
            ingredient_name=name,
            quantity=ri.quantity,
            unit=ri.unit,
            raw_text=ri.raw_text,
            status="have" if on_hand else "staple" if is_staple(name) else "missing",
            related=[] if on_hand else related(list(kitchen.stock), name),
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
        mine=recipe.household_id is not None,
    )


@router.get("", response_model=RecipeResults)
def search_recipes(
    household_id: str | None = None,
    q: str = Query(default="", max_length=100),
    max_minutes: int | None = Query(default=None, ge=1),
    nutrition: list[Literal["high_protein", "lower_calorie"]] = Query(default=[]),
    kind: Literal["meal", "side", "bread", "dessert", "drink"] | None = None,
    page: int = Query(default=1, ge=1),
    db: Session = Depends(get_db),
):
    found = index.search(db, household_id, q, max_minutes, tuple(nutrition), kind)
    start = (page - 1) * PAGE_SIZE
    return RecipeResults(results=[_card(match) for match in found[start:start + PAGE_SIZE]], total=len(found))


@router.get("/home", response_model=RecipeHome)
def recipe_home(household_id: str, db: Session = Depends(get_db)):
    sections = index.home(db, household_id)
    return RecipeHome(**{name: [_card(match) for match in matches] for name, matches in vars(sections).items()})


@router.get("/{recipe_id}", response_model=RecipeOut)
def get_recipe(recipe_id: int, household_id: str, db: Session = Depends(get_db)):
    return _details(db, get_recipe_or_404(db, recipe_id, household_id), household_id)


@router.delete("/{recipe_id}", status_code=204)
def delete_recipe(recipe_id: int, household_id: str, db: Session = Depends(get_db)):
    recipe = get_recipe_or_404(db, recipe_id, household_id)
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
