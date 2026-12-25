import json
import os
import subprocess
import sys
import time
from pathlib import Path

import jwt
import pytest
from cryptography.hazmat.primitives.asymmetric import ec
from fastapi import Depends, FastAPI
from fastapi.testclient import TestClient

from app import auth
from tests.conftest import make_token

app = FastAPI()


@app.get("/who")
def who(user: auth.User = Depends(auth.current_user)):
    return user


def ask(token=None):
    headers = {"Authorization": f"Bearer {token}"} if token else {}
    return TestClient(app).get("/who", headers=headers)


def test_valid_token_gives_the_user():
    response = ask(make_token("id-1", user_metadata={"full_name": "Kam G"}))
    assert response.status_code == 200
    assert response.json() == {"id": "id-1", "name": "Kam G", "email": "id-1@example.com", "is_anonymous": False}


def test_anonymous_user():
    body = ask(make_token("id-2", email=None, is_anonymous=True, user_metadata=None)).json()
    assert body == {"id": "id-2", "name": None, "email": None, "is_anonymous": True}


@pytest.mark.parametrize("token", [
    None,
    "garbage",
    make_token(exp=int(time.time()) - 60),
    make_token(exp=None),
    make_token(sub=None),
    make_token(aud="anon"),
    make_token(aud=None),
    make_token(iss="https://other.supabase.co/auth/v1"),
    make_token(iss=None),
    make_token(key=ec.generate_private_key(ec.SECP256R1())),
    make_token(key="a-shared-secret-that-is-long-enough-to-use", algorithm="HS256"),
    make_token(key=None, algorithm="none"),
], ids=["missing", "garbage", "expired", "no-exp", "no-sub", "wrong-aud", "no-aud", "wrong-iss", "no-iss",
        "other-key", "hs256", "unsigned"])
def test_bad_tokens_are_401(token):
    assert ask(token).status_code == 401


def test_unknown_key_is_401(monkeypatch):
    class NoMatch:
        def get_signing_key_from_jwt(self, token):
            raise jwt.PyJWKClientError("Unable to find a signing key")

    monkeypatch.setattr(auth, "keys", NoMatch())
    assert ask(make_token()).status_code == 401


def test_unreachable_keys_is_503(monkeypatch):
    class Down:
        def get_signing_key_from_jwt(self, token):
            raise jwt.PyJWKClientConnectionError("timed out")

    monkeypatch.setattr(auth, "keys", Down())
    response = ask(make_token())
    assert response.status_code == 503
    assert response.json()["detail"] == "Can't check your sign-in right now. Try again."


def test_missing_supabase_url_stops_the_app():
    env = {**os.environ, "SUPABASE_URL": ""}
    result = subprocess.run(
        [sys.executable, "-c", "import app.auth"],
        cwd=Path(__file__).resolve().parents[1], env=env, capture_output=True, text=True)
    assert result.returncode != 0
    assert "SUPABASE_URL" in result.stderr


def test_a_token_from_a_clock_slightly_ahead_is_fine():
    assert ask(make_token(iat=int(time.time()) + 10)).status_code == 200
    assert ask(make_token(iat=int(time.time()) + 300)).status_code == 401


def test_a_maintenance_page_instead_of_keys_is_503(monkeypatch):
    class Html:
        def get_signing_key_from_jwt(self, token):
            json.loads("<html>")

    monkeypatch.setattr(auth, "keys", Html())
    assert ask(make_token()).status_code == 503
