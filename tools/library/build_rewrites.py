"""Put the rewritten recipes together into backend/app/library/rewrites.txt and check them.

Run from backend/: python ../tools/library/build_rewrites.py FOLDER
"""

import gzip
import json
import re
import sys
from pathlib import Path

sys.path.insert(0, ".")
from app.ingredient_rules import HERBS_AND_SPICES
from app.library.load import DEFAULT, REWRITES, apply_rewrite, read_rewrites
from app.matching import basic_of, canonical, normalize_ingredient_name, seasoning_of

folder = Path(sys.argv[1])
keys = json.loads((folder / "keys.json").read_text())
problems = []

texts: dict[int, list[str]] = {}
for path in sorted(folder.glob("b[0-9].txt")):
    for block in re.split(r"(?m)^(?=@\d)", path.read_text()):
        if block.strip():
            head, *lines = block.strip().splitlines()
            number, rest = head[1:].split(" ", 1)
            texts[int(number)] = [rest, *lines]


def added(line: str) -> str:
    """"+1 1/2 tsp cumin" in the format the loader reads."""
    match = re.fullmatch(r"\+((?:\d+ )?\d+(?:/\d+)?) (?:(tsp|tbsp|pinch) )?(.+)", line)
    amount = 0.0
    for part in match[1].split():
        top, _, bottom = part.partition("/")
        amount += int(top) / int(bottom or 1)
    return f"!{line} | {round(amount, 3):g} | {match[2] or 'each'} | {normalize_ingredient_name(match[3])}"


# Seasoning worked into recipes that were written before we added any.
for block in re.split(r"(?m)^(?=@\d)", (folder / "seasoning.txt").read_text()):
    if not block.strip():
        continue
    head, *lines = block.strip().splitlines()
    recipe = texts[int(head[1:])]
    for line in lines:
        if line[0] in "+!":
            recipe.append(line)
        else:
            old, new = line.split(" ~~ ")
            found = [i for i, step in enumerate(recipe) if i and old in step]
            if len(found) != 1:
                problems.append(f"{head}: {old!r} is there {len(found)} times")
                continue
            recipe[found[0]] = recipe[found[0]].replace(old, new)

records = {record["key"]: record for record in json.loads(gzip.decompress(DEFAULT.read_bytes()))}
blocks = []
for number, key in enumerate(keys):
    if number not in texts:
        problems.append(f"@{number} is not written")
        continue
    head, *lines = texts[number]
    extra = [added(line) if line[0] == "+" else line for line in lines if line[0] in "+!"]
    for i, line in enumerate(extra):
        # A new name for a vague line: take the line out and add the new one.
        if not line.startswith("!+") and line.count(" | ") == 3:
            old, new = line.split(" => ")
            extra[i] = f"{old} => -\n!+{new}"
    blocks.append("\n".join([f"@{key} | {head}", *extra, *(line for line in lines if line[0] not in "+!")]))
text = "\n\n".join(blocks) + "\n"

MEAT = re.compile(r"\b(chicken|turkey|beef|pork|lamb|veal|sausage|burger|patties|salmon|tilapia)\b", re.I)
for number, (key, rewrite) in enumerate(read_rewrites(text).items()):
    record = records[key]
    try:
        recipe = apply_rewrite(record, rewrite)
    except ValueError as error:
        problems.append(f"@{number} {error}")
        continue
    steps = " ".join(recipe["steps"]).lower()
    seen = {}
    for raw, name, *_ in recipe["ingredients"]:
        jar = seasoning_of(canonical(name))
        if jar in seen:
            problems.append(f"@{number} has {jar} twice: {seen[jar]!r} and {raw!r}")
        if jar:
            seen[jar] = raw
    for raw, name, *_ in rewrite["added"]:
        if basic_of(canonical(name)) is None and "+" not in raw:
            problems.append(f"@{number} adds {name!r}, which isn't a seasoning we know")
        word = re.sub(r"^(dried|ground|smoked) | (powder|seed|flake|leaf)$", "", name).split()[-1]
        if word not in steps and not re.search("spices|cajun|herb", steps):
            problems.append(f"@{number} never uses {name}")
    if not 3 <= len(recipe["steps"]) <= 9:
        problems.append(f"@{number} has {len(recipe['steps'])} steps")
    if MEAT.search(steps) and not re.search(r"\d+°F|steaming hot|no pink|cooked|corned|ham", steps, re.I):
        problems.append(f"@{number} never says when the meat is done")

print(*problems, sep="\n")
print(len(blocks), "recipes,", len(problems), "to look at")
if "--write" in sys.argv:
    REWRITES.write_text(text, encoding="utf-8")
