import sys

from app.db import SessionLocal
from app.library.load import load_library

if sys.argv[1:] != ["load"]:
    raise SystemExit("usage: python -m app.library load")
with SessionLocal() as db:
    result = load_library(db)
print(f"Recipe library: {result.added} added, {result.updated} updated, {result.hidden} hidden")
