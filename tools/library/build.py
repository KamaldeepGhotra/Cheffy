"""Build backend/app/library/library.json.gz. See README.md in this folder."""

import argparse
import gzip
import json
import statistics
from collections import Counter
from multiprocessing import Pool
from pathlib import Path

import clean  # puts the backend on the import path
import sources
from app.matching import is_staple
from nutrition import FLAVORINGS, Nutrition, find_food, load_foods, nutrition

OUTPUT = Path(__file__).resolve().parents[2] / "backend" / "app" / "library" / "library.json.gz"
DEFAULT_SERVINGS = 4
SENSIBLE_CALORIES = (20, 1500)  # a serving outside this means the recipe was misread


def per_serving(total: Nutrition | None, servings: int | None) -> dict | None:
    # Without stated servings, "per serving" would be a guess shown as a fact.
    if total is None or servings is None:
        return None
    if not SENSIBLE_CALORIES[0] <= total.calories / servings <= SENSIBLE_CALORIES[1]:
        return None
    return {name: round(value / servings, 1) for name, value in vars(total).items()}


def to_record(recipe: sources.RawRecipe, foods) -> dict:
    return {
        "key": recipe.key,
        "name": recipe.title,
        "kind": recipe.kind,
        "source_name": recipe.source_name,
        "source_url": recipe.source_url,
        "minutes": recipe.minutes,
        "servings": recipe.servings or DEFAULT_SERVINGS,
        "servings_estimated": recipe.servings is None,
        "nutrition": per_serving(nutrition(recipe.ingredients, foods), recipe.servings),
        "steps": recipe.steps,
        "ingredients": [[line.raw, line.name, line.quantity, line.unit] for line in recipe.ingredients if line.name],
    }


def read_all(data: Path) -> list[sources.RawRecipe]:
    # Public Domain Recipes first: they are the more careful of two duplicates.
    recipes = sources.read_public_domain(data / "public-domain-recipes" / "content")
    recipes += sources.read_wikibooks(data / "wikibooks" / "recipes_parsed.json")
    for recipe in recipes:
        recipe.lines = [line for line in recipe.lines if not clean.is_heading(line)]
    unique = sorted({line for recipe in recipes for line in recipe.lines})
    with Pool(4) as pool:
        parsed = dict(zip(unique, pool.map(clean.parse_line, unique, chunksize=300)))
    for recipe in recipes:
        recipe.ingredients = [parsed[line] for line in recipe.lines]
    return recipes


def report(everything: list, kept: list, records: list[dict], foods) -> None:
    lines = [line for recipe in kept for line in recipe.ingredients]
    meals = [record for record in records if record["kind"] == "meal"]
    print(f"read {len(everything)}, kept {len(kept)}: {dict(Counter(r['kind'] for r in records))}")
    print(f"meals with stated servings {sum(not r['servings_estimated'] for r in meals)}, "
          f"time {sum(bool(r['minutes']) for r in meals)}, nutrition {sum(bool(r['nutrition']) for r in meals)}")
    print(f"lines with an amount {sum(line.quantity is not None for line in lines) / len(lines):.0%}, "
          f"with a USDA food {sum(find_food(line.name, foods) is not None for line in lines) / len(lines):.0%}")

    known = [(total.calories, r.servings) for r in kept if r.servings and r.kind == "meal"
             and (total := nutrition(r.ingredients, foods))]
    divisor = statistics.median(calories / servings for calories, servings in known)
    by_calories = statistics.mean(abs(max(1, round(c / divisor)) - s) for c, s in known)
    always = statistics.mean(abs(DEFAULT_SERVINGS - s) for _, s in known)
    print(f"guessing servings: from calories ({divisor:.0f} each) off by {by_calories:.1f}, "
          f"always {DEFAULT_SERVINGS} off by {always:.1f}, on {len(known)} meals")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("data", type=Path, help="folder to keep the downloaded sources in")
    data = parser.parse_args().data
    sources.download_all(data)
    foods = load_foods(data / "usda")

    everything = read_all(data)
    kept = clean.drop_duplicates([recipe for recipe in everything if clean.is_usable(recipe)])
    for recipe in kept:
        recipe.kind = clean.kind_of(recipe)
        # Nothing but spices is a spice mix, whatever its title says.
        if all(is_staple(line.name) or FLAVORINGS.search(line.name) for line in recipe.ingredients):
            recipe.kind = "side" if recipe.kind == "meal" else recipe.kind
    records = sorted((to_record(recipe, foods) for recipe in kept), key=lambda record: record["key"])

    OUTPUT.parent.mkdir(parents=True, exist_ok=True)
    text = json.dumps(records, ensure_ascii=False, separators=(",", ":"))
    # No timestamp, so the same input always gives the same file.
    OUTPUT.write_bytes(gzip.compress(text.encode(), 9, mtime=0))
    report(everything, kept, records, foods)
    print(f"wrote {OUTPUT.name}: {OUTPUT.stat().st_size / 1e6:.2f} MB")


if __name__ == "__main__":
    main()
