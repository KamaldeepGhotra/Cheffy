"""Kitchens and the people in them. The code says household, the app says kitchen."""

import re
import secrets

from fastapi import HTTPException
from sqlalchemy.orm import Session

from app.models import Household, InventoryItem, MealPlanEntry, Profile, Recipe, RecipeIngredient, ShoppingItem
from app.schemas import KitchenOut, MemberOut, MeOut
from app.shopping import put_on_list
from app.stock import put_in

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
        for model in (InventoryItem, Recipe, MealPlanEntry, ShoppingItem)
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


def find_invited(db: Session, code: str) -> Household:
    """The kitchen an invite code opens, however the code was typed."""
    wanted = re.sub(r"[\s-]", "", code).upper()
    household = db.query(Household).filter_by(invite_code=wanted, is_demo=False).first()
    if household is None:
        raise HTTPException(status_code=404, detail="This invite no longer works. Ask for a new link.")
    return household


def delete_household(db: Session, household_id: int) -> None:
    """Delete a kitchen, everything in it and anyone still in it. Does not commit."""
    # The deletes below go straight to the database, so changes still in memory must be there first.
    db.flush()
    recipes = db.query(Recipe.id).filter_by(household_id=household_id)
    db.query(MealPlanEntry).filter_by(household_id=household_id).delete()
    db.query(InventoryItem).filter_by(household_id=household_id).delete()
    db.query(ShoppingItem).filter_by(household_id=household_id).delete()
    db.query(RecipeIngredient).filter(RecipeIngredient.recipe_id.in_(recipes)).delete()
    db.query(Recipe).filter_by(household_id=household_id).delete()
    db.query(Profile).filter_by(household_id=household_id).delete()
    db.query(Household).filter_by(id=household_id).delete()


def _lock_both(db: Session, profile: Profile, code: str) -> tuple[int, int]:
    """Lock the caller's kitchen and the invited one, and return their ids."""
    while True:
        old_id, invited = profile.household_id, find_invited(db, code)
        if invited.id == old_id:
            raise HTTPException(status_code=409, detail="You're already in this kitchen.")
        new_id, new_code = invited.id, invited.invite_code
        # Always the lowest id first, so two people joining each other can't block one another.
        locked = (
            db.query(Household).filter(Household.id.in_([old_id, new_id])).order_by(Household.id)
            .populate_existing().with_for_update().all())
        db.refresh(profile)
        if len(locked) == 2 and profile.household_id == old_id and invited.invite_code == new_code:
            return old_id, new_id
        # Something changed while this waited its turn, so look again.
        db.rollback()


def _bring(db: Session, old_id: int, new_id: int) -> None:
    for item in db.query(InventoryItem).filter_by(household_id=old_id).all():
        put_in(db, new_id, item.ingredient_id, item.quantity, item.unit, item.added_date)
        db.delete(item)
    for item in db.query(ShoppingItem).filter_by(household_id=old_id).all():
        put_on_list(db, new_id, item.name, item.quantity, item.unit, item.recipes)
        db.delete(item)
    # Recipes keep their ids, so meals and copied_from_id still point at the right ones.
    db.query(Recipe).filter_by(household_id=old_id).update({"household_id": new_id})
    db.query(MealPlanEntry).filter_by(household_id=old_id).update({"household_id": new_id})


def _unassign(db: Session, profile: Profile) -> None:
    db.query(MealPlanEntry).filter_by(household_id=profile.household_id, assigned_to_id=profile.id).update(
        {"assigned_to_id": None})


def join(db: Session, profile: Profile, code: str, bring_items: bool | None) -> None:
    """Move someone into the kitchen the code opens, all or nothing."""
    old_id, new_id = _lock_both(db, profile, code)
    if len(members(db, old_id)) > 1:
        if bring_items is not None:
            raise HTTPException(status_code=409, detail="Someone joined your kitchen, so its things stay there.")
        _unassign(db, profile)
        profile.household_id = new_id
    else:
        if bring_items is None and has_items(db, old_id):
            raise HTTPException(status_code=409, detail="Choose whether to bring your things.")
        if bring_items:
            _bring(db, old_id, new_id)
        profile.household_id = new_id
        delete_household(db, old_id)
    db.commit()


def leave(db: Session, profile: Profile) -> None:
    """Move someone to a new empty kitchen. Expects their current one to be locked."""
    if len(members(db, profile.household_id)) == 1:
        raise HTTPException(status_code=409, detail="You're the only one in this kitchen.")
    _unassign(db, profile)
    profile.household_id = create_household(db, kitchen_name(profile.display_name)).id
    db.commit()
