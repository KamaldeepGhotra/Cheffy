from collections import defaultdict
from dataclasses import dataclass, field
from datetime import date
from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session, joinedload
from app.db import get_db
from app.ingredient_rules import WATER
from app.matching import canonical, is_staple
from app.models import InventoryItem, MealPlanEntry, Recipe
from app.schemas import GroceryListRequest, GroceryListResponse, GroceryLine, StockNote
from app.stock import Need, allocate
from app.units import from_base, normalize_unit, to_base

router = APIRouter(tags=["grocery"])


@dataclass
class _Line:
    ingredient_id: int
    name: str
    unit: str | None  # the first recipe's unit, which the line is shown in
    amount: float | None = None  # in base units; None when no recipe gives an amount
    recipes: list[str] = field(default_factory=list)

    def need(self) -> Need:
        return Need(self.name, None if self.amount is None else from_base(self.amount, self.unit), self.unit)


def _lines(db: Session, servings_by_recipe: dict[int, int]) -> list[_Line]:
    # One line per ingredient and kind of unit, whatever name each recipe uses for it.
    lines: dict[tuple[str, str | None], _Line] = {}
    for recipe_id, servings in servings_by_recipe.items():
        recipe = db.query(Recipe).filter_by(id=recipe_id).first()
        if recipe is None:
            continue
        # Recipe quantities cover the whole recipe, so scale by the portions actually wanted.
        scale = servings / recipe.servings
        for ri in recipe.ingredients:
            name = ri.ingredient.name
            if canonical(name) == WATER:
                continue
            if ri.quantity is None:
                kind, amount, unit = None, None, None
            else:
                (kind, amount), unit = to_base(ri.quantity * scale, ri.unit), normalize_unit(ri.unit)
            line = lines.setdefault((canonical(name), kind), _Line(ri.ingredient_id, name, unit))
            if amount is not None:
                line.amount = (line.amount or 0.0) + amount
            if recipe.name not in line.recipes:
                line.recipes.append(recipe.name)

    # "Parsley to serve" needs no line of its own when another recipe says how much parsley.
    for key, kind in [k for k in lines if k[1] is None]:
        other = next((line for (k, other_kind), line in lines.items() if k == key and other_kind), None)
        if other:
            other.recipes += [name for name in lines.pop((key, kind)).recipes if name not in other.recipes]
    return list(lines.values())


def _build_list(
    db: Session,
    household_id: str,
    servings_by_recipe: dict[int, int],
    reserved_servings: dict[int, int] | None = None,
) -> GroceryListResponse:
    items = (
        db.query(InventoryItem)
        .options(joinedload(InventoryItem.ingredient))
        .filter_by(household_id=household_id)
        .order_by(InventoryItem.added_date, InventoryItem.id)
        .all()
    )
    left: dict[int, float] = {}
    allocate(items, [line.need() for line in _lines(db, reserved_servings or {})], left)

    lines = _lines(db, servings_by_recipe)
    result = GroceryListResponse(have=[], need=[], check=[])
    for line, got in zip(lines, allocate(items, [line.need() for line in lines], left)):
        enough = not got.short if line.amount is not None else bool(got.unconvertible)
        if enough:
            group = result.have
        elif is_staple(line.name) and not got.taken:
            group = result.check
        else:
            group = result.need
        needed = got.need.quantity if enough else got.short
        group.append(GroceryLine(
            ingredient_id=line.ingredient_id,
            ingredient_name=line.name,
            # Rounded because going through grams and back turns 2 lb into 1.9999999999999998.
            needed=None if line.amount is None else round(needed, 6),
            unit=line.unit,
            recipes=line.recipes,
            also_have=[
                StockNote(name=item.ingredient.name, quantity=item.quantity, unit=item.unit)
                for item in got.unconvertible
            ] if line.amount is not None else [],
        ))
    return result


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
