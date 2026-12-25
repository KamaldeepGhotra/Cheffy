"""These need a real Postgres, because SQLite has no row locks. The README says how to start one.

Skipped unless TEST_DATABASE_URL is set. They wipe the database, so it must be called cheffy_test.
"""

import os
import subprocess
import sys
import threading
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, make_url, text
from sqlalchemy.orm import sessionmaker

from app.db import get_db, normalize_database_url
from app.main import app
from tests.conftest import make_token

BACKEND = Path(__file__).resolve().parents[2]
URL = os.environ.get("TEST_DATABASE_URL")
if URL:
    URL = normalize_database_url(URL)
    assert make_url(URL).database == "cheffy_test", "TEST_DATABASE_URL must point at a database named cheffy_test"


def pytest_collection_modifyitems(items):
    if not URL:
        for item in items:
            if BACKEND / "tests" / "postgres" in item.path.parents:
                item.add_marker(pytest.mark.skip(reason="TEST_DATABASE_URL is not set"))


def alembic(*args):
    result = subprocess.run(
        [sys.executable, "-m", "alembic", *args], cwd=BACKEND, env={**os.environ, "DATABASE_URL": URL},
        capture_output=True, text=True)
    assert result.returncode == 0, result.stdout + result.stderr


@pytest.fixture()
def empty_database():
    # Waiting for a lock forever would look like a hang, so a deadlock or a stuck test fails instead.
    engine = create_engine(URL, pool_size=30, connect_args={"options": "-c lock_timeout=10000"})
    with engine.begin() as db:
        db.execute(text("DROP SCHEMA public CASCADE"))
        db.execute(text("CREATE SCHEMA public"))
    yield engine
    engine.dispose()


@pytest.fixture()
def sessions(empty_database):
    alembic("upgrade", "head")
    return sessionmaker(autoflush=False, bind=empty_database)


@pytest.fixture()
def pg(sessions):
    """A session for setting up and checking. Every request gets its own, as in the real app."""
    def own_session():
        with sessions() as db:
            yield db

    app.dependency_overrides[get_db] = own_session
    with sessions() as db:
        yield db
    app.dependency_overrides.clear()


def sign_in(user_id, **claims):
    return TestClient(app, headers={"Authorization": f"Bearer {make_token(user_id, **claims)}"})


def together(*calls):
    """Run the calls at the same moment and return their answers in order."""
    barrier = threading.Barrier(len(calls))
    answers = [None] * len(calls)

    def run(position, call):
        barrier.wait()
        try:
            answers[position] = call()
        except Exception as error:
            answers[position] = error

    threads = [threading.Thread(target=run, args=pair) for pair in enumerate(calls)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(30)
        assert not thread.is_alive(), "still waiting after 30 seconds"
    for answer in answers:
        if isinstance(answer, Exception):
            raise answer
    return answers
