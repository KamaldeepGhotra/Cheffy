from fastapi import APIRouter, Depends
from sqlalchemy import func, or_
from sqlalchemy.orm import Session
from app.auth import current_household
from app.db import get_db
from app.matching import rank_by_name
from app.models import Household, Ingredient, InventoryItem, RecipeIngredient
from app.schemas import IngredientMatch

router = APIRouter(prefix="/ingredients", tags=["ingredients"])


# An ingredient in fewer recipes than this is too odd to suggest while someone types.
COMMON = 5


@router.get("/search", response_model=list[IngredientMatch])
def search_ingredients(
    q: str,
    limit: int = 5,
    household: Household = Depends(current_household),
    db: Session = Depends(get_db),
):
    common = (
        db.query(RecipeIngredient.ingredient_id)
        .group_by(RecipeIngredient.ingredient_id)
        .having(func.count() >= COMMON)
    )
    own = db.query(InventoryItem.ingredient_id).filter_by(household_id=household.id)
    known = db.query(Ingredient).filter(or_(Ingredient.id.in_(common), Ingredient.id.in_(own)))
    matches = rank_by_name(known, q)[:limit]
    return [IngredientMatch(id=ingredient.id, name=ingredient.name, score=score) for ingredient, score in matches]
