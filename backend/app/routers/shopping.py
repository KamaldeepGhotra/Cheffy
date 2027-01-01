from collections import defaultdict
from dataclasses import dataclass, field
from datetime import date, timedelta
from typing import Annotated

from fastapi import APIRouter, Body, Depends, HTTPException
from sqlalchemy import and_, or_
from sqlalchemy.orm import Session, joinedload

from app.auth import current_household, locked_household
from app.db import get_db
from app.library.index import read_kitchen
from app.matching import canonical, resolve_or_create_ingredient, seasoning_of
from app.models import Household, InventoryItem, MealPlanEntry, Recipe, ShoppingItem
from app.routers.inventory import get_item_or_404
from app.routers.recipes import get_recipe_or_404
from app.schemas import Bought, Buy, PlanLine, ShoppingItemOut, ShoppingLine, ShoppingList, StockNote
from app.shopping import find_food, move_to_groceries, put_on_list, take_back
from app.stock import Need, allocate
from app.units import from_base, normalize_unit, to_base

router = APIRouter(prefix="/shopping", tags=["shopping"])


@dataclass
class _Coming:
    """Something on the shopping list, standing in for stock."""
    ingredient: ShoppingItem  # only its name is used
    quantity: float | None
    unit: str | None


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
            # Nobody buys a teaspoon of cumin, so a seasoning is listed by its jar.
            jar = seasoning_of(canonical(ri.ingredient.name))
            name = jar or ri.ingredient.name
            if jar or ri.quantity is None:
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


def _plan_lines(db: Session, household: Household, on_list: list[ShoppingItem], today: date) -> list[PlanLine]:
    """What uncooked meals planned for this week and the next seven days need, beyond what is there."""
    monday = today - timedelta(days=today.weekday())
    entries = (
        db.query(MealPlanEntry)
        .filter_by(household_id=household.id, cooked_at=None)
        .filter(or_(
            MealPlanEntry.week_start == monday,
            and_(MealPlanEntry.week_start == monday + timedelta(days=7), MealPlanEntry.day < today.weekday()),
        ))
        .order_by(MealPlanEntry.id)
    )
    servings: dict[int, int] = defaultdict(int)
    for entry in entries:
        servings[entry.recipe_id] += entry.servings
    kitchen = read_kitchen(db, household.id)
    lines = [
        line for line in _lines(db, servings)
        if not kitchen.basics.include(key := canonical(line.name)) and not (seasoning_of(key) and kitchen.has(key))]
    if not lines:
        return []

    stock = (
        db.query(InventoryItem)
        .options(joinedload(InventoryItem.ingredient))
        .filter_by(household_id=household.id)
        .order_by(InventoryItem.added_date, InventoryItem.id)
        .all()
    )
    # Things already on the list count as good as bought, so nothing is listed twice.
    coming = [_Coming(item, item.quantity, item.unit) for item in on_list]
    result = []
    for line, got in zip(lines, allocate([*stock, *coming], [line.need() for line in lines])):
        listed = any(isinstance(row, _Coming) for row in got.unconvertible)
        if listed or got.unknown or (not got.short if line.amount is not None else bool(got.unconvertible)):
            continue
        result.append(PlanLine(
            ingredient_id=line.ingredient_id,
            name=line.name,
            # Rounded because going through grams and back turns 2 lb into 1.9999999999999998.
            quantity=None if line.amount is None else round(got.short, 6),
            unit=line.unit,
            recipes=line.recipes,
            also_have=[
                StockNote(name=item.ingredient.name, quantity=item.quantity, unit=item.unit)
                for item in got.unconvertible],
        ))
    return result


def _items(db: Session, household_id: int) -> list[ShoppingItem]:
    return db.query(ShoppingItem).filter_by(household_id=household_id).order_by(ShoppingItem.id).all()


def _get_item_or_404(db: Session, item_id: int, household_id: int) -> ShoppingItem:
    item = db.query(ShoppingItem).filter_by(id=item_id, household_id=household_id).first()
    if item is None:
        raise HTTPException(status_code=404, detail="This isn't on the list anymore")
    return item


# The browser sends today because only it knows the local date.
@router.get("", response_model=ShoppingList)
def get_list(today: date, household: Household = Depends(current_household), db: Session = Depends(get_db)):
    items = _items(db, household.id)
    return ShoppingList(items=items, plan=_plan_lines(db, household, items, today))


@router.post("", response_model=list[ShoppingItemOut])
def add_items(
    payload: Annotated[list[ShoppingLine], Body(min_length=1, max_length=50)],
    household: Household = Depends(locked_household),
    db: Session = Depends(get_db),
):
    for line in payload:
        put_on_list(
            db, household.id, line.name, line.quantity,
            None if line.quantity is None else normalize_unit(line.unit), line.recipes)
    db.commit()
    return _items(db, household.id)


@router.post("/recipes/{recipe_id}", response_model=list[ShoppingItemOut])
def add_missing(
    recipe_id: int, household: Household = Depends(locked_household), db: Session = Depends(get_db)
):
    recipe = get_recipe_or_404(db, recipe_id, household.id)
    kitchen = read_kitchen(db, household.id)
    missing: dict[tuple[str, str | None], ShoppingLine] = {}
    for ri in recipe.ingredients:
        key = canonical(ri.ingredient.name)
        if kitchen.has(key) or seasoning_of(key):
            continue
        unit = None if ri.quantity is None else normalize_unit(ri.unit)
        line = missing.setdefault((key, unit), ShoppingLine(name=ri.ingredient.name, unit=unit))
        if ri.quantity is not None:
            line.quantity = (line.quantity or 0) + ri.quantity
    for jar in kitchen.missing_seasonings(ri.ingredient.name for ri in recipe.ingredients):
        missing[jar, None] = ShoppingLine(name=jar)
    # Those with an amount first, so "and some more to serve" joins them.
    for line in sorted(missing.values(), key=lambda line: line.quantity is None):
        put_on_list(db, household.id, line.name, line.quantity, line.unit, [recipe.name])
    db.commit()
    return _items(db, household.id)


@router.delete("/{item_id}", status_code=204)
def delete_item(
    item_id: int, household: Household = Depends(locked_household), db: Session = Depends(get_db)
):
    db.delete(_get_item_or_404(db, item_id, household.id))
    db.commit()


# Food goes into the groceries. Anything else is only ticked off.
@router.post("/buy", response_model=Bought)
def buy(payload: Buy, household: Household = Depends(locked_household), db: Session = Depends(get_db)):
    if payload.line:
        line = payload.line
    else:
        item = _get_item_or_404(db, payload.item_id, household.id)
        line = ShoppingLine(name=item.name, quantity=item.quantity, unit=item.unit, recipes=item.recipes)
        db.delete(item)
    bought = Bought(line=None if payload.line else line, grocery_id=None, added=line.quantity, was="new")
    food = find_food(db, line.name, household.id)
    if food is None and line.recipes:
        food = resolve_or_create_ingredient(db, line.name, household.id)
    if food:
        unit = None if line.quantity is None else normalize_unit(line.unit)
        row, bought.was = move_to_groceries(db, household.id, food, line.quantity, unit)
        bought.grocery_id = row.id
    db.commit()
    return bought


@router.post("/undo", status_code=204)
def undo(payload: Bought, household: Household = Depends(locked_household), db: Session = Depends(get_db)):
    if payload.grocery_id is not None:
        take_back(db, get_item_or_404(db, payload.grocery_id, household.id), payload.added, payload.was)
    if payload.line:
        line = payload.line
        put_on_list(db, household.id, line.name, line.quantity, line.unit, line.recipes)
    db.commit()
