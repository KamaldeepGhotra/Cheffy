import os
import time

# Set before the app is imported: it reads its sign-in address once, at start.
os.environ["SUPABASE_URL"] = "https://test.supabase.co"

import jwt
import pytest
from cryptography.hazmat.primitives.asymmetric import ec
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool
from app.kitchens import create_household
from app.library import index
from app.models import Profile
from app import auth, limits
from app.db import Base, get_db
from app.main import app
from app import models  # noqa: F401 ensures models are registered on Base


@pytest.fixture()
def db_session():
    engine = create_engine(
        "sqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(engine)
    TestingSessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)
    session = TestingSessionLocal()
    try:
        yield session
    finally:
        session.close()


@pytest.fixture(autouse=True)
def fresh_limits():
    limits.reset()


@pytest.fixture(autouse=True)
def fresh_library_index():
    index.reset()


SIGNING_KEY = ec.generate_private_key(ec.SECP256R1())


class FakeKeys:
    """Stands in for downloading Supabase's public keys. The check itself is the real one."""

    def get_signing_key_from_jwt(self, token):
        return jwt.PyJWK.from_dict(jwt.algorithms.ECAlgorithm.to_jwk(SIGNING_KEY.public_key(), as_dict=True))


@pytest.fixture(autouse=True)
def fake_signing_keys(monkeypatch):
    monkeypatch.setattr(auth, "keys", FakeKeys())


def make_token(user_id="kam", key=SIGNING_KEY, algorithm="ES256", **claims):
    payload = {
        "sub": user_id,
        "aud": "authenticated",
        "iss": "https://test.supabase.co/auth/v1",
        "exp": int(time.time()) + 3600,
        "email": f"{user_id}@example.com",
        "is_anonymous": False,
        "user_metadata": {},
        **claims,
    }
    return jwt.encode({name: value for name, value in payload.items() if value is not None}, key, algorithm=algorithm)


@pytest.fixture()
def client_for(db_session):
    """Makes a client signed in as someone: client_for("kam")."""
    app.dependency_overrides[get_db] = lambda: db_session

    def make(user_id="kam", **claims):
        return TestClient(app, headers={"Authorization": f"Bearer {make_token(user_id, **claims)}"})

    yield make
    app.dependency_overrides.clear()


def make_kitchen(db, *user_ids, name="Kitchen"):
    """A kitchen whose members are already signed up under these ids."""
    household = create_household(db, name)
    db.add_all(Profile(id=user_id, display_name=user_id.title(), household_id=household.id) for user_id in user_ids)
    db.commit()
    return household


# The two kitchens most tests need. A test database is empty, so their ids are always these.
HOME, OTHER = 1, 2


@pytest.fixture()
def two_kitchens(db_session):
    """Kam and Sam share one kitchen; Olive has another."""
    assert make_kitchen(db_session, "kam", "sam", name="Home").id == HOME
    assert make_kitchen(db_session, "olive", name="Other").id == OTHER


@pytest.fixture()
def client(client_for, two_kitchens):
    return client_for("kam")


@pytest.fixture()
def other_client(client_for, two_kitchens):
    return client_for("olive")
