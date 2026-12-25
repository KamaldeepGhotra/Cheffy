from datetime import date, datetime, timezone
from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session
from app.cooking import deduct_stock, restore_stock
from app.db import get_db
from app.models import MealPlanEntry, Recipe
from app.schemas import CookResult, MealPlanEntryCreate, MealPlanEntryOut, MealPlanEntryUpdate

router = APIRouter(prefix="/meal-plan", tags=["meal-plan"])


def _to_out(entry: MealPlanEntry) -> MealPlanEntryOut:
    return MealPlanEntryOut(
        id=entry.id,
        week_start=entry.week_start,
        day=entry.day,
        recipe_id=entry.recipe_id,
        recipe_name=entry.recipe.name,
        servings=entry.servings,
        assigned_to=entry.assigned_to,
        cooked_at=entry.cooked_at,
    )


def _get_entry_or_404(db: Session, entry_id: int) -> MealPlanEntry:
    entry = db.query(MealPlanEntry).filter_by(id=entry_id).first()
    if not entry:
        raise HTTPException(status_code=404, detail="Meal plan entry not found")
    return entry


@router.get("", response_model=list[MealPlanEntryOut])
def get_week(household_id: str, week_start: date, db: Session = Depends(get_db)):
    entries = (
        db.query(MealPlanEntry)
        .filter_by(household_id=household_id, week_start=week_start)
        .order_by(MealPlanEntry.day.asc().nulls_first(), MealPlanEntry.id)
        .all()
    )
    return [_to_out(e) for e in entries]


@router.post("", response_model=MealPlanEntryOut, status_code=201)
def add_entry(payload: MealPlanEntryCreate, db: Session = Depends(get_db)):
    if not db.query(Recipe).filter_by(id=payload.recipe_id).first():
        raise HTTPException(status_code=404, detail="Recipe not found")
    entry = MealPlanEntry(**payload.model_dump())
    db.add(entry)
    db.commit()
    db.refresh(entry)
    return _to_out(entry)


@router.patch("/{entry_id}", response_model=MealPlanEntryOut)
def update_entry(entry_id: int, payload: MealPlanEntryUpdate, db: Session = Depends(get_db)):
    entry = _get_entry_or_404(db, entry_id)
    fields = payload.model_dump(exclude_unset=True)
    if "servings" in fields and entry.cooked_at is not None:
        raise HTTPException(status_code=409, detail="Undo cooking before changing the servings")
    for field, value in fields.items():
        setattr(entry, field, value)
    db.commit()
    db.refresh(entry)
    return _to_out(entry)


@router.delete("/{entry_id}", status_code=204)
def delete_entry(entry_id: int, db: Session = Depends(get_db)):
    entry = _get_entry_or_404(db, entry_id)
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


@router.post("/{entry_id}/cook", response_model=CookResult)
def cook_entry(entry_id: int, db: Session = Depends(get_db)):
    entry = _get_entry_or_404(db, entry_id)
    if not _claim(db, entry_id, cooked=True):
        raise HTTPException(status_code=409, detail="This meal is already marked as cooked")
    entry.cooked_deductions, check = deduct_stock(db, entry)
    db.commit()
    db.refresh(entry)
    return CookResult(entry=_to_out(entry), check=check)


@router.delete("/{entry_id}/cook", response_model=MealPlanEntryOut)
def undo_cook(entry_id: int, db: Session = Depends(get_db)):
    entry = _get_entry_or_404(db, entry_id)
    if not _claim(db, entry_id, cooked=False):
        raise HTTPException(status_code=409, detail="This meal isn't marked as cooked")
    restore_stock(db, entry)
    entry.cooked_deductions = None
    db.commit()
    db.refresh(entry)
    return _to_out(entry)
