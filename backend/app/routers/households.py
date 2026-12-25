from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.auth import current_household, current_profile
from app.db import get_db
from app.kitchens import me_out
from app.models import Household, Profile
from app.schemas import HouseholdUpdate, MeOut

router = APIRouter(prefix="/households", tags=["households"])


@router.patch("", response_model=MeOut)
def rename_household(
    payload: HouseholdUpdate,
    household: Household = Depends(current_household),
    profile: Profile = Depends(current_profile),
    db: Session = Depends(get_db),
):
    household.name = payload.name
    db.commit()
    return me_out(db, profile)
