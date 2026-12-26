from datetime import date, datetime, timezone
from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session
from app.auth import current_household, locked_household
from app.cooking import deduct_stock, restore_stock, use_up
from app.db import get_db
from app.models import Household, MealPlanEntry, Profile
from app.routers.inventory import get_item_or_404
from app.routers.recipes import get_recipe_or_404
from app.schemas import (
    CookRecipe,
    CookResult,
    ItemToCheck,
    MealPlanEntryCreate,
    MealPlanEntryOut,
    MealPlanEntryUpdate,
    UsedUp,
)

router = APIRouter(prefix="/meal-plan", tags=["meal-plan"])


def _to_out(entry: MealPlanEntry) -> MealPlanEntryOut:
    return MealPlanEntryOut(
        id=entry.id,
        week_start=entry.week_start,
        day=entry.day,
        recipe_id=entry.recipe_id,
        recipe_name=entry.recipe.name,
        servings=entry.servings,
        assigned_to_id=entry.assigned_to_id,
        assigned_to_name=entry.assigned_to.display_name if entry.assigned_to else None,
        cooked_at=entry.cooked_at,
    )


def _get_entry_or_404(db: Session, entry_id: int, household_id: int) -> MealPlanEntry:
    entry = db.query(MealPlanEntry).filter_by(id=entry_id, household_id=household_id).first()
    if not entry:
        raise HTTPException(status_code=404, detail="Meal plan entry not found")
    return entry


def _check_assignee(db: Session, profile_id: str | None, household_id: int) -> None:
    if profile_id is not None and not db.query(Profile).filter_by(id=profile_id, household_id=household_id).first():
        raise HTTPException(status_code=422, detail="That person isn't in this kitchen")


@router.get("", response_model=list[MealPlanEntryOut])
def get_week(
    week_start: date,
    household: Household = Depends(current_household),
    db: Session = Depends(get_db),
):
    entries = (
        db.query(MealPlanEntry)
        .filter_by(household_id=household.id, week_start=week_start)
        .order_by(MealPlanEntry.day.asc().nulls_first(), MealPlanEntry.id)
        .all()
    )
    return [_to_out(e) for e in entries]


@router.post("", response_model=MealPlanEntryOut, status_code=201)
def add_entry(
    payload: MealPlanEntryCreate,
    household: Household = Depends(locked_household),
    db: Session = Depends(get_db),
):
    get_recipe_or_404(db, payload.recipe_id, household.id)
    _check_assignee(db, payload.assigned_to_id, household.id)
    entry = MealPlanEntry(household_id=household.id, **payload.model_dump())
    db.add(entry)
    db.commit()
    db.refresh(entry)
    return _to_out(entry)


@router.patch("/{entry_id}", response_model=MealPlanEntryOut)
def update_entry(
    entry_id: int,
    payload: MealPlanEntryUpdate,
    household: Household = Depends(locked_household),
    db: Session = Depends(get_db),
):
    entry = _get_entry_or_404(db, entry_id, household.id)
    fields = payload.model_dump(exclude_unset=True)
    _check_assignee(db, fields.get("assigned_to_id"), household.id)
    if "servings" in fields and entry.cooked_at is not None:
        raise HTTPException(status_code=409, detail="Undo cooking before changing the servings")
    for field, value in fields.items():
        setattr(entry, field, value)
    db.commit()
    db.refresh(entry)
    return _to_out(entry)


@router.delete("/{entry_id}", status_code=204)
def delete_entry(
    entry_id: int,
    household: Household = Depends(locked_household),
    db: Session = Depends(get_db),
):
    entry = _get_entry_or_404(db, entry_id, household.id)
    db.delete(entry)
    db.commit()


def _claim(db: Session, entry_id: int, cooked: bool) -> bool:
    """Flip the cooked state in one conditional update, so two phones can't both change the stock."""
    current = MealPlanEntry.cooked_at.is_(None) if cooked else MealPlanEntry.cooked_at.is_not(None)
    value = datetime.now(timezone.utc) if cooked else None
    changed = (
        db.query(MealPlanEntry)
        .filter(MealPlanEntry.id == entry_id, current)
        .update({"cooked_at": value}, synchronize_session="fetch")
    )
    return changed == 1


def _cook(db: Session, entry: MealPlanEntry, planned: bool) -> CookResult:
    if not _claim(db, entry.id, cooked=True):
        raise HTTPException(status_code=409, detail="This meal is already marked as cooked")
    entry.cooked_deductions, check = deduct_stock(db, entry)
    items = [ItemToCheck(item_id=row.id, name=row.ingredient.name) for row in check]
    db.commit()
    db.refresh(entry)
    return CookResult(entry=_to_out(entry), planned=planned, check=items)


# Cooks this week's planned meal if there is one, so it isn't left on the plan to cook again.
@router.post("/cook", response_model=CookResult)
def cook_recipe(
    payload: CookRecipe,
    household: Household = Depends(locked_household),
    db: Session = Depends(get_db),
):
    recipe = get_recipe_or_404(db, payload.recipe_id, household.id)
    waiting = (
        db.query(MealPlanEntry)
        .filter_by(household_id=household.id, week_start=payload.week_start, recipe_id=recipe.id, cooked_at=None)
        .order_by(MealPlanEntry.id)
        .all()
    )
    entry = min(waiting, key=lambda entry: entry.day != payload.day, default=None)
    if entry:
        return _cook(db, entry, planned=True)
    entry = MealPlanEntry(household_id=household.id, servings=recipe.servings, **payload.model_dump())
    db.add(entry)
    db.flush()
    return _cook(db, entry, planned=False)


@router.post("/{entry_id}/cook", response_model=CookResult)
def cook_entry(
    entry_id: int,
    household: Household = Depends(locked_household),
    db: Session = Depends(get_db),
):
    entry = _get_entry_or_404(db, entry_id, household.id)
    return _cook(db, entry, planned=True)


@router.post("/{entry_id}/used-up", status_code=204)
def used_up(
    entry_id: int,
    payload: UsedUp,
    household: Household = Depends(locked_household),
    db: Session = Depends(get_db),
):
    entry = _get_entry_or_404(db, entry_id, household.id)
    item = get_item_or_404(db, payload.item_id, household.id)
    if entry.cooked_at is None:
        raise HTTPException(status_code=409, detail="This meal isn't marked as cooked")
    use_up(db, entry, item)
    db.commit()


@router.delete("/{entry_id}/cook", response_model=MealPlanEntryOut)
def undo_cook(
    entry_id: int,
    remove: bool = False,  # also take the meal off the plan, when cooking put it there
    household: Household = Depends(locked_household),
    db: Session = Depends(get_db),
):
    entry = _get_entry_or_404(db, entry_id, household.id)
    if not _claim(db, entry_id, cooked=False):
        raise HTTPException(status_code=409, detail="This meal isn't marked as cooked")
    restore_stock(db, entry)
    entry.cooked_deductions = None
    restored = _to_out(entry)
    if remove:
        db.delete(entry)
    db.commit()
    return restored
