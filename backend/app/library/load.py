import gzip
import json
import re
from dataclasses import dataclass
from pathlib import Path

from sqlalchemy.orm import Session, selectinload

from app.ingredient_rules import DRIED_HERBS
from app.models import Ingredient, Recipe, RecipeIngredient

DEFAULT = Path(__file__).with_name("library.json.gz")
REWRITES = Path(__file__).with_name("rewrites.txt")


@dataclass
class LoadResult:
    added: int = 0
    updated: int = 0
    hidden: int = 0


def _fields(record: dict) -> dict:
    nutrition = record["nutrition"] or {}
    return {
        "name": record["name"],
        "kind": record["kind"],
        "source": "library",
        "source_name": record["source_name"],
        "source_url": record["source_url"],
        "minutes": record["minutes"],
        "servings": record["servings"],
        "servings_estimated": record["servings_estimated"],
        "instructions": "\n".join(record["steps"]),
        "calories": nutrition.get("calories"),
        "protein": nutrition.get("protein"),
        "fat": nutrition.get("fat"),
        "carbs": nutrition.get("carbs"),
        "hidden": False,
    }


_FRESH = re.compile(r"fresh|lea[fv]|sprig|chopped|minced|torn|snipped", re.I)


def _jar(row: list) -> list:
    """"1 tsp oregano" means the dried kind, unless the line says otherwise."""
    raw, name, quantity, unit = row
    dried = name in DRIED_HERBS and unit == "tsp" and not _FRESH.search(raw)
    return [raw, f"dried {name}" if dried else name, quantity, unit]


def read_rewrites(text: str) -> dict[str, dict]:
    """Our own version of some recipes, by library key. tools/library/README.md describes the format."""
    found: dict[str, dict] = {}
    for line in filter(None, map(str.strip, text.splitlines())):
        if line.startswith("@"):
            key, minutes, _about = (part.strip() for part in line[1:].split(" | ", 2))
            if key in found:
                raise ValueError(f"{key} is there twice")
            rewrite = found[key] = {"minutes": int(minutes), "steps": [], "added": [], "changed": []}
        elif line.startswith("!+"):
            raw, quantity, unit, name = (part.strip() for part in line[2:].split(" | "))
            rewrite["added"].append([raw, name, float(quantity) if quantity else None, unit or None])
        elif line.startswith("!"):
            old, _, new = line[1:].partition(" => ")
            rewrite["changed"].append((old.strip(), None if new.strip() == "-" else [p.strip() for p in new.split(" | ")]))
        else:
            rewrite["steps"].append(line)
    return found


def apply_rewrite(record: dict, rewrite: dict) -> dict:
    ingredients = [list(row) for row in record["ingredients"]]
    for old, new in rewrite["changed"]:
        at = next((i for i, row in enumerate(ingredients) if row[0].startswith(old)), None)
        if at is None:
            raise ValueError(f"{record['key']} has no ingredient line that starts with {old!r}")
        if new is None:
            del ingredients[at]
        else:
            raw, quantity, unit = new
            ingredients[at] = [raw, ingredients[at][1], float(quantity), unit]
    return {
        **record,
        "minutes": rewrite["minutes"],
        "steps": rewrite["steps"],
        "ingredients": ingredients + rewrite["added"],
        # Worked out from amounts that turned out to be wrong.
        "nutrition": None if rewrite["changed"] else record["nutrition"],
    }


def load_library(db: Session, path: Path = DEFAULT, rewrites: Path | None = REWRITES) -> LoadResult:
    """Make the shared recipes match the file. Safe to run on every start.

    Recipes keep their ids, and one that left the file is hidden rather than deleted,
    because meal plans point at them.
    """
    records = json.loads(gzip.decompress(Path(path).read_bytes()))
    ours = read_rewrites(rewrites.read_text(encoding="utf-8")) if rewrites else {}
    records = [apply_rewrite(record, ours[record["key"]]) if record["key"] in ours else record for record in records]
    records = [{**record, "ingredients": [_jar(row) for row in record["ingredients"]]} for record in records]
    result = LoadResult()

    ids = dict(db.query(Ingredient.name, Ingredient.id).all())
    names = {row[1] for record in records for row in record["ingredients"]}
    new = [Ingredient(name=name) for name in sorted(names - ids.keys())]
    db.add_all(new)
    db.flush()
    ids.update((ingredient.name, ingredient.id) for ingredient in new)

    existing = {
        recipe.library_key: recipe
        for recipe in db.query(Recipe).options(selectinload(Recipe.ingredients)).filter(Recipe.library_key.is_not(None))
    }
    for record in records:
        fields = _fields(record)
        rows = [(raw, ids[name], quantity, unit) for raw, name, quantity, unit in record["ingredients"]]
        recipe = existing.pop(record["key"], None)
        if recipe is None:
            recipe = Recipe(library_key=record["key"])
            db.add(recipe)
            result.added += 1
        elif (
            all(getattr(recipe, name) == value for name, value in fields.items())
            and [(ri.raw_text, ri.ingredient_id, ri.quantity, ri.unit) for ri in recipe.ingredients] == rows
        ):
            continue
        else:
            result.updated += 1
        for name, value in fields.items():
            setattr(recipe, name, value)
        recipe.ingredients = [
            RecipeIngredient(raw_text=raw, ingredient_id=ingredient_id, quantity=quantity, unit=unit, position=position)
            for position, (raw, ingredient_id, quantity, unit) in enumerate(rows)
        ]

    for recipe in existing.values():
        if not recipe.hidden:
            recipe.hidden = True
            result.hidden += 1
    db.commit()
    return result
