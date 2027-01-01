from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session, joinedload

from app.auth import current_household, locked_household
from app.basics import list_basics, list_seasonings, set_basic, set_seasoning
from app.db import get_db
from app.matching import canonical, seasoning_of
from app.models import Household, InventoryItem
from app.schemas import BasicOut, BasicUpdate

router = APIRouter(prefix="/basics", tags=["basics"])
seasonings = APIRouter(prefix="/seasonings", tags=["basics"])


def _to_out(household: Household) -> list[BasicOut]:
    return [BasicOut(name=name, on=on) for name, on in list_basics(household)]


@router.get("", response_model=list[BasicOut])
def get_basics(household: Household = Depends(current_household)):
    return _to_out(household)


# One at a time, so two people changing different basics both get what they chose.
@router.patch("", response_model=list[BasicOut])
def change_basic(
    payload: BasicUpdate, household: Household = Depends(locked_household), db: Session = Depends(get_db)
):
    try:
        set_basic(household, payload.name, payload.on)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc))
    db.commit()
    return _to_out(household)


def _in_stock(db: Session, household: Household) -> list[tuple[str | None, InventoryItem]]:
    rows = db.query(InventoryItem).options(joinedload(InventoryItem.ingredient)).filter_by(household_id=household.id)
    return [(seasoning_of(canonical(row.ingredient.name)), row) for row in rows]


def _seasonings_out(db: Session, household: Household) -> list[BasicOut]:
    stock = frozenset(name for name, _ in _in_stock(db, household) if name)
    return [BasicOut(name=name, on=on) for name, on in list_seasonings(household, stock)]


@seasonings.get("", response_model=list[BasicOut])
def get_seasonings(household: Household = Depends(current_household), db: Session = Depends(get_db)):
    return _seasonings_out(db, household)


@seasonings.patch("", response_model=list[BasicOut])
def change_seasoning(
    payload: BasicUpdate, household: Household = Depends(locked_household), db: Session = Depends(get_db)
):
    try:
        set_seasoning(household, payload.name, payload.on)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc))
    if not payload.on:
        # Someone may have typed it in as a grocery. Not having it means that one is gone too.
        gone = seasoning_of(canonical(payload.name))
        for name, row in _in_stock(db, household):
            if gone and name == gone:
                db.delete(row)
    db.commit()
    return _seasonings_out(db, household)
