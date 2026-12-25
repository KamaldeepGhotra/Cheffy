import gzip
import json
from dataclasses import dataclass
from pathlib import Path

from sqlalchemy.orm import Session, selectinload

from app.models import Ingredient, Recipe, RecipeIngredient

DEFAULT = Path(__file__).with_name("library.json.gz")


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


def load_library(db: Session, path: Path = DEFAULT) -> LoadResult:
    """Make the shared recipes match the file. Safe to run on every start.

    Recipes keep their ids, and one that left the file is hidden rather than deleted,
    because meal plans point at them.
    """
    records = json.loads(gzip.decompress(Path(path).read_bytes()))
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
