import os
from dataclasses import dataclass

import jwt
from dotenv import load_dotenv
from fastapi import Depends, HTTPException
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

load_dotenv()

SUPABASE_URL = os.environ.get("SUPABASE_URL", "").strip().rstrip("/")
if not SUPABASE_URL:
    raise RuntimeError("Set SUPABASE_URL to your Supabase project's address, like https://<ref>.supabase.co")

ISSUER = f"{SUPABASE_URL}/auth/v1"
keys = jwt.PyJWKClient(f"{ISSUER}/.well-known/jwks.json", timeout=10)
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
            options={"require": ["exp", "aud", "iss", "sub"]},
        )
    except jwt.PyJWKClientConnectionError:
        # Not the person's fault, so don't sign them out.
        raise HTTPException(status_code=503, detail="Can't check your sign-in right now. Try again.")
    except jwt.PyJWTError:
        raise signed_out
    return User(
        id=claims["sub"],
        name=(claims.get("user_metadata") or {}).get("full_name"),
        email=claims.get("email") or None,
        is_anonymous=claims.get("is_anonymous") is True,
    )
