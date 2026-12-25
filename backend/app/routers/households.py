from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from app.auth import current_household, current_profile, locked_household
from app.db import get_db
from app.kitchens import find_invited, join, leave, me_out, members, unused_invite_code
from app.limits import spend
from app.models import Household, Profile
from app.schemas import HouseholdUpdate, InvitePreview, JoinRequest, MeOut

router = APIRouter(prefix="/households", tags=["households"])


@router.patch("", response_model=MeOut)
def rename_household(
    payload: HouseholdUpdate,
    household: Household = Depends(locked_household),
    profile: Profile = Depends(current_profile),
    db: Session = Depends(get_db),
):
    household.name = payload.name
    db.commit()
    return me_out(db, profile)


def real_household(household: Household = Depends(current_household)) -> Household:
    if household.is_demo:
        raise HTTPException(status_code=403, detail="Sign in with Google to share a kitchen")
    return household


def _count_code_try(profile: Profile) -> None:
    spend([(f"codes:{profile.id}", 20)], "Too many tries. Wait an hour.")


@router.post("/invite-code", response_model=MeOut, dependencies=[Depends(real_household)])
def reset_invite_code(
    household: Household = Depends(locked_household),
    profile: Profile = Depends(current_profile),
    db: Session = Depends(get_db),
):
    household.invite_code = unused_invite_code(db)
    db.commit()
    return me_out(db, profile)


@router.get("/invites/{code}", response_model=InvitePreview, dependencies=[Depends(real_household)])
def preview_invite(code: str, profile: Profile = Depends(current_profile), db: Session = Depends(get_db)):
    _count_code_try(profile)
    household = find_invited(db, code)
    return InvitePreview(
        kitchen_name=household.name,
        member_names=[member.display_name for member in members(db, household.id)],
    )


# Not locked_household: joining locks both kitchens itself, in a fixed order.
@router.post("/join", response_model=MeOut, dependencies=[Depends(real_household)])
def join_household(payload: JoinRequest, profile: Profile = Depends(current_profile), db: Session = Depends(get_db)):
    _count_code_try(profile)
    join(db, profile, payload.code, payload.bring_items)
    return me_out(db, profile)


@router.post("/leave", response_model=MeOut, dependencies=[Depends(real_household)])
def leave_household(
    household: Household = Depends(locked_household),
    profile: Profile = Depends(current_profile),
    db: Session = Depends(get_db),
):
    leave(db, profile)
    return me_out(db, profile)
