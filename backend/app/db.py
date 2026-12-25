import asyncio
import os
from dotenv import load_dotenv
from fastapi import Depends
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker, declarative_base

load_dotenv()


def normalize_database_url(url: str) -> str:
    """Supabase and Render hand out postgres:// or postgresql:// URLs; SQLAlchemy needs the psycopg dialect spelled out."""
    for prefix in ("postgres://", "postgresql://"):
        if url.startswith(prefix):
            return "postgresql+psycopg://" + url[len(prefix):]
    return url


DATABASE_URL = normalize_database_url(os.environ.get("DATABASE_URL", "sqlite:///./cheffy.db"))

# SQLAlchemy's defaults, written down because get_db depends on them.
POOL = {"pool_pre_ping": True, "pool_size": 5, "max_overflow": 10}

if DATABASE_URL.startswith("sqlite"):
    engine = create_engine(DATABASE_URL, connect_args={"check_same_thread": False})
else:
    engine = create_engine(DATABASE_URL, **POOL)
SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)
Base = declarative_base()


_slots = asyncio.Semaphore(POOL["pool_size"] + POOL["max_overflow"])


async def db_slot():
    """Wait here, without holding a thread, until a connection is free.

    A request keeps its connection from one dependency to the next and needs a thread for each.
    If other requests filled every thread waiting for a connection, neither side could go on.
    """
    async with _slots:
        yield


def get_db(slot: None = Depends(db_slot)):
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()
