from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session
from app.auth import current_household
from app.db import get_db
from app.matching import suggest_ingredients
from app.models import Household
from app.schemas import IngredientMatch

router = APIRouter(prefix="/ingredients", tags=["ingredients"])


@router.get("/search", response_model=list[IngredientMatch])
def search_ingredients(
    q: str,
    limit: int = Query(default=5, ge=1, le=20),
    household: Household = Depends(current_household),
    db: Session = Depends(get_db),
):
    return suggest_ingredients(db, q, household.id, limit)
