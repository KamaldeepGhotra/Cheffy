from collections import defaultdict
from dataclasses import dataclass, field
from datetime import date
from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session
from app.db import get_db
from app.models import InventoryItem, MealPlanEntry, Recipe
from app.schemas import GroceryListRequest, GroceryListResponse, GroceryLine, StockNote
from app.units import from_base, normalize_unit, to_base

router = APIRouter(tags=["grocery"])


# Stock this close to the need counts as enough, so unit rounding never says "buy 2 g".
ENOUGH = 0.99

# (ingredient id, kind of unit); amounts are in that kind's base unit.
StockKey = tuple[int, str]


@dataclass
class _Need:
    unit: str  # the first recipe's unit, which the line is shown in
    name: str
    amount: float = 0.0
    recipes: list[str] = field(default_factory=list)


def _needs(db: Session, servings_by_recipe: dict[int, int]) -> dict[StockKey, _Need]:
    needs: dict[StockKey, _Need] = {}
    for recipe_id, servings in servings_by_recipe.items():
        recipe = db.query(Recipe).filter_by(id=recipe_id).first()
        if recipe is None:
            continue
        # Recipe quantities cover the whole recipe, so scale by the portions actually wanted.
        scale = servings / recipe.servings
        for ri in recipe.ingredients:
            kind, amount = to_base(ri.quantity * scale, ri.unit)
            need = needs.setdefault(
                (ri.ingredient_id, kind), _Need(unit=normalize_unit(ri.unit), name=ri.ingredient.name))
            need.amount += amount
            if recipe.name not in need.recipes:
                need.recipes.append(recipe.name)
    return needs


def _build_list(
    db: Session,
    household_id: str,
    servings_by_recipe: dict[int, int],
    reserved_servings: dict[int, int] | None = None,
) -> GroceryListResponse:
    items = db.query(InventoryItem).filter_by(household_id=household_id).all()
    on_hand: dict[StockKey, float] = defaultdict(float)
    for item in items:
        kind, amount = to_base(item.quantity, item.unit)
        on_hand[(item.ingredient_id, kind)] += amount

    for key, reserved in _needs(db, reserved_servings or {}).items():
        on_hand[key] = max(0.0, on_hand[key] - reserved.amount)

    have: list[GroceryLine] = []
    need: list[GroceryLine] = []
    for (ingredient_id, kind), wanted in _needs(db, servings_by_recipe).items():
        available = on_hand[(ingredient_id, kind)]
        enough = available >= wanted.amount * ENOUGH
        line = GroceryLine(
            ingredient_id=ingredient_id,
            ingredient_name=wanted.name,
            # Rounded because going through grams and back turns 2 lb into 1.9999999999999998.
            needed=round(from_base(wanted.amount if enough else wanted.amount - available, wanted.unit), 6),
            unit=wanted.unit,
            recipes=wanted.recipes,
            also_have=[
                StockNote(quantity=item.quantity, unit=item.unit)
                for item in items
                if item.ingredient_id == ingredient_id and to_base(item.quantity, item.unit)[0] != kind
            ],
        )
        (have if enough else need).append(line)

    return GroceryListResponse(have=have, need=need)


def _servings_by_recipe(entries: list[MealPlanEntry]) -> dict[int, int]:
    servings: dict[int, int] = defaultdict(int)
    for entry in entries:
        servings[entry.recipe_id] += entry.servings
    return dict(servings)


@router.post("/grocery-list", response_model=GroceryListResponse)
def generate_grocery_list(payload: GroceryListRequest, db: Session = Depends(get_db)):
    servings = {recipe_id: payload.servings.get(recipe_id, 1) for recipe_id in payload.recipe_ids}
    return _build_list(db, payload.household_id, servings)


# Everything the household is still going to cook this week, whether or not it has a day yet.
# The browser sends current_week because only it knows the local date. Stock needed by uncooked
# meals from then until this list's week is set aside first, so it isn't promised twice.
@router.get("/grocery-list", response_model=GroceryListResponse)
def week_grocery_list(
    household_id: str,
    week_start: date,
    current_week: date | None = None,
    db: Session = Depends(get_db),
):
    uncooked = (
        db.query(MealPlanEntry)
        .filter_by(household_id=household_id, cooked_at=None)
        .order_by(MealPlanEntry.id)
    )
    this_week = uncooked.filter(MealPlanEntry.week_start == week_start).all()
    earlier = []
    if current_week:
        earlier = uncooked.filter(
            MealPlanEntry.week_start >= current_week, MealPlanEntry.week_start < week_start
        ).all()

    return _build_list(db, household_id, _servings_by_recipe(this_week), _servings_by_recipe(earlier))
