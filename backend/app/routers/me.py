from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.auth import current_profile
from app.db import get_db
from app.kitchens import me_out
from app.models import Profile
from app.schemas import MeOut, MeUpdate

router = APIRouter(prefix="/me", tags=["me"])


@router.get("", response_model=MeOut)
def get_me(profile: Profile = Depends(current_profile), db: Session = Depends(get_db)):
    return me_out(db, profile)


@router.patch("", response_model=MeOut)
def update_me(payload: MeUpdate, profile: Profile = Depends(current_profile), db: Session = Depends(get_db)):
    profile.display_name = payload.display_name
    db.commit()
    return me_out(db, profile)
