import asyncio
import time

import httpx
from sqlalchemy import create_engine, event
from sqlalchemy.orm import sessionmaker

from app import db as app_db
from app.main import app
from tests.conftest import make_kitchen, make_token
from tests.postgres.conftest import URL


def test_a_burst_of_requests_does_not_freeze_the_app(pg, monkeypatch):
    make_kitchen(pg, "kam")
    app.dependency_overrides.clear()  # this one is about the real get_db
    engine = create_engine(URL, **{**app_db.POOL, "pool_timeout": 5})
    # Roughly what a network adds, so that requests overlap as they do when hosted.
    event.listen(engine, "before_cursor_execute", lambda *args: time.sleep(0.002))
    monkeypatch.setattr(app_db, "SessionLocal", sessionmaker(autoflush=False, bind=engine))

    async def burst():
        headers = {"Authorization": f"Bearer {make_token('kam')}"}
        egg = {"ingredient_name": "egg", "quantity": 1, "unit": "each"}
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app, raise_app_exceptions=False), base_url="http://test", timeout=60) as client:
            adds = [asyncio.create_task(client.post("/inventory", json=egg, headers=headers)) for _ in range(80)]
            await asyncio.sleep(0.1)
            started = time.monotonic()
            await client.get("/health")
            waited = time.monotonic() - started
            codes = [answer.status_code for answer in await asyncio.gather(*adds)]
            stock = (await client.get("/inventory", headers=headers)).json()
        return codes, waited, stock

    try:
        codes, waited, stock = asyncio.run(asyncio.wait_for(burst(), 20))
    finally:
        engine.dispose()
    assert set(codes) <= {200, 201}
    assert waited < 2
    assert [item["quantity"] for item in stock] == [80]
