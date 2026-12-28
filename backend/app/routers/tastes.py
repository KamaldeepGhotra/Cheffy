from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.auth import current_profile
from app.db import get_db
from app.models import Profile
from app.schemas import TastesOut, TastesUpdate
from app.tastes import AVOID, CUISINES, DISHES, read_tastes

# Each person has their own, also in a shared kitchen.
router = APIRouter(prefix="/me/tastes", tags=["me"])


def _to_out(profile: Profile) -> TastesOut:
    tastes = read_tastes(profile)
    return TastesOut(
        cuisines=list(CUISINES), dishes=list(DISHES), avoidable=list(AVOID),
        likes=sorted(tastes.likes), avoid=sorted(tastes.avoid))


@router.get("", response_model=TastesOut)
def get_tastes(profile: Profile = Depends(current_profile)):
    return _to_out(profile)


@router.put("", response_model=TastesOut)
def save_tastes(
    payload: TastesUpdate, profile: Profile = Depends(current_profile), db: Session = Depends(get_db)
):
    profile.tastes = payload.model_dump()
    db.commit()
    return _to_out(profile)
