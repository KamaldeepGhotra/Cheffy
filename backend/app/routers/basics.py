from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from app.auth import current_household, locked_household
from app.basics import list_basics, set_basic
from app.db import get_db
from app.models import Household
from app.schemas import BasicOut, BasicUpdate

router = APIRouter(prefix="/basics", tags=["basics"])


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
