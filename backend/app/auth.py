import json
import os
from dataclasses import dataclass
from datetime import date

import jwt
from dotenv import load_dotenv
from fastapi import Depends, HTTPException
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.db import get_db
from app.demo import create_demo
from app.kitchens import create_household, kitchen_name
from app.models import Household, Profile

load_dotenv()

SUPABASE_URL = os.environ.get("SUPABASE_URL", "").strip().rstrip("/")
if not SUPABASE_URL:
    raise RuntimeError("Set SUPABASE_URL to your Supabase project's address, like https://<ref>.supabase.co")

ISSUER = f"{SUPABASE_URL}/auth/v1"
keys = jwt.PyJWKClient(f"{ISSUER}/.well-known/jwks.json", timeout=3)
bearer = HTTPBearer(auto_error=False)


@dataclass(frozen=True)
class User:
    id: str
    name: str | None
    email: str | None
    is_anonymous: bool


def current_user(credentials: HTTPAuthorizationCredentials | None = Depends(bearer)) -> User:
    signed_out = HTTPException(status_code=401, detail="Sign in to continue", headers={"WWW-Authenticate": "Bearer"})
    if credentials is None:
        raise signed_out
    token = credentials.credentials
    try:
        claims = jwt.decode(
            token,
            keys.get_signing_key_from_jwt(token),
            # Never HS256: that would mean keeping a signing secret here.
            algorithms=["ES256", "RS256"],
            audience="authenticated",
            issuer=ISSUER,
            leeway=30,  # seconds the two servers' clocks may differ
            options={"require": ["exp", "aud", "iss", "sub"]},
        )
    except (jwt.PyJWKClientConnectionError, json.JSONDecodeError):
        # Supabase is down or answers with an error page. Not the person's fault, so don't sign them out.
        raise HTTPException(status_code=503, detail="Can't check your sign-in right now. Try again.")
    except jwt.PyJWTError:
        raise signed_out
    return User(
        id=claims["sub"],
        name=(claims.get("user_metadata") or {}).get("full_name"),
        email=claims.get("email") or None,
        is_anonymous=claims.get("is_anonymous") is True,
    )


def display_name(user: User) -> str:
    # The name comes from metadata people can edit, so it may be missing, huge or not text.
    name = user.name if isinstance(user.name, str) else ""
    name = " ".join(name.split()) or (user.email or "").partition("@")[0] or "Cook"
    return name[:50].strip()


def current_profile(
    this_week: date | None = None, user: User = Depends(current_user), db: Session = Depends(get_db)
) -> Profile:
    """The caller's profile, created with its own kitchen the first time they come.

    `this_week` is the Monday on the caller's own calendar, for planning a demo kitchen's meals.
    """
    profile = db.get(Profile, user.id)
    if profile:
        return profile
    try:
        if user.is_anonymous:
            profile = create_demo(db, user.id, this_week)
        else:
            name = display_name(user)
            household = create_household(db, kitchen_name(name))
            profile = Profile(id=user.id, display_name=name, household_id=household.id)
            db.add(profile)
        db.commit()
    except IntegrityError:
        # The app's first requests arrive together, and another one got here first.
        db.rollback()
        profile = db.get(Profile, user.id)
        if profile is None:
            raise
    return profile


def locked_household(profile: Profile = Depends(current_profile), db: Session = Depends(get_db)) -> Household:
    """The caller's kitchen, for requests that change it. They run one at a time per kitchen,
    so nothing read after this can change before it is written back."""
    while True:
        household = (
            db.query(Household).filter_by(id=profile.household_id).populate_existing().with_for_update().first())
        # They may have changed kitchens while this waited its turn.
        db.refresh(profile)
        if household and household.id == profile.household_id:
            return household
        db.rollback()


def current_household(profile: Profile = Depends(current_profile), db: Session = Depends(get_db)) -> Household:
    return db.get(Household, profile.household_id)
