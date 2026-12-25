from fastapi import APIRouter, Depends, HTTPException, Response
from sqlalchemy.orm import Session
from app.auth import current_household, locked_household
from app.db import get_db
from app.matching import resolve_or_create_ingredient
from app.models import Household, InventoryItem
from app.schemas import InventoryItemCreate, InventoryItemOut, InventoryItemUpdate
from app.units import normalize_unit

router = APIRouter(prefix="/inventory", tags=["inventory"])


def _to_out(item: InventoryItem) -> InventoryItemOut:
    return InventoryItemOut(
        id=item.id,
        ingredient_id=item.ingredient_id,
        ingredient_name=item.ingredient.name,
        quantity=item.quantity,
        unit=item.unit,
        added_date=item.added_date,
    )


def _get_item_or_404(db: Session, item_id: int, household_id: int) -> InventoryItem:
    item = db.query(InventoryItem).filter_by(id=item_id, household_id=household_id).first()
    if not item:
        raise HTTPException(status_code=404, detail="Inventory item not found")
    return item


@router.post("", response_model=InventoryItemOut, status_code=201)
def add_inventory_item(
    payload: InventoryItemCreate,
    response: Response,
    household: Household = Depends(locked_household),
    db: Session = Depends(get_db),
):
    try:
        ingredient = resolve_or_create_ingredient(db, payload.ingredient_name, household.id)
    except ValueError:
        raise HTTPException(status_code=422, detail="Ingredient name is empty")
    unit = normalize_unit(payload.unit)
    item = (
        db.query(InventoryItem)
        .filter_by(household_id=household.id, ingredient_id=ingredient.id, unit=unit)
        .first()
    )
    if item:
        item.quantity += payload.quantity
        response.status_code = 200
    else:
        item = InventoryItem(
            ingredient_id=ingredient.id,
            household_id=household.id,
            quantity=payload.quantity,
            unit=unit,
        )
        db.add(item)
    db.commit()
    db.refresh(item)
    return _to_out(item)


@router.get("", response_model=list[InventoryItemOut])
def list_inventory(household: Household = Depends(current_household), db: Session = Depends(get_db)):
    items = db.query(InventoryItem).filter_by(household_id=household.id).all()
    return [_to_out(item) for item in items]


@router.patch("/{item_id}", response_model=InventoryItemOut)
def update_inventory_item(
    item_id: int,
    payload: InventoryItemUpdate,
    household: Household = Depends(locked_household),
    db: Session = Depends(get_db),
):
    item = _get_item_or_404(db, item_id, household.id)
    fields = payload.model_dump(exclude_unset=True)
    quantity = fields.get("quantity", item.quantity)
    unit = normalize_unit(fields.get("unit", item.unit))
    # One row per ingredient and unit, the same rule adding follows.
    same_unit = (
        db.query(InventoryItem)
        .filter_by(household_id=item.household_id, ingredient_id=item.ingredient_id, unit=unit)
        .filter(InventoryItem.id != item.id)
        .first()
    )
    if same_unit:
        same_unit.quantity += quantity
        db.delete(item)
        item = same_unit
    else:
        item.quantity = quantity
        item.unit = unit
    db.commit()
    db.refresh(item)
    return _to_out(item)


@router.delete("/{item_id}", status_code=204)
def delete_inventory_item(
    item_id: int,
    household: Household = Depends(locked_household),
    db: Session = Depends(get_db),
):
    item = _get_item_or_404(db, item_id, household.id)
    db.delete(item)
    db.commit()
