"""Kitchens and the people in them. The code says household, the app says kitchen."""

import secrets

from sqlalchemy.orm import Session

from app.models import Household, InventoryItem, MealPlanEntry, Profile, Recipe
from app.schemas import KitchenOut, MemberOut, MeOut

# Without 0/O and 1/I/L, which people misread.
CODE_ALPHABET = "ABCDEFGHJKMNPQRSTUVWXYZ23456789"
CODE_LENGTH = 6


def new_invite_code() -> str:
    return "".join(secrets.choice(CODE_ALPHABET) for _ in range(CODE_LENGTH))


def unused_invite_code(db: Session) -> str:
    while True:
        code = new_invite_code()
        if db.query(Household).filter_by(invite_code=code).first() is None:
            return code


def create_household(db: Session, name: str, is_demo: bool = False) -> Household:
    """Does not commit."""
    household = Household(name=name, invite_code=unused_invite_code(db), is_demo=is_demo)
    db.add(household)
    db.flush()
    return household


def kitchen_name(display_name: str) -> str:
    return f"{display_name[:40].strip()}'s kitchen"


def has_items(db: Session, household_id: int) -> bool:
    return any(
        db.query(model.id).filter_by(household_id=household_id).first()
        for model in (InventoryItem, Recipe, MealPlanEntry)
    )


def members(db: Session, household_id: int) -> list[Profile]:
    return db.query(Profile).filter_by(household_id=household_id).order_by(Profile.created_at, Profile.id).all()


def me_out(db: Session, profile: Profile) -> MeOut:
    household = db.get(Household, profile.household_id)
    return MeOut(
        id=profile.id,
        display_name=profile.display_name,
        is_demo=household.is_demo,
        kitchen=KitchenOut(
            id=household.id,
            name=household.name,
            invite_code=None if household.is_demo else household.invite_code,
            members=[MemberOut(id=m.id, display_name=m.display_name) for m in members(db, household.id)],
            has_items=has_items(db, household.id),
        ),
    )
