"""Download the open recipe and nutrition data, and read both recipe sources into one shape."""

import hashlib
import json
import re
import subprocess
import urllib.request
import zipfile
from dataclasses import dataclass, field
from pathlib import Path

WIKIBOOKS_REVISION = "49fb73ea07d2a1380c15197db5589934937457ed"
WIKIBOOKS_URL = f"https://huggingface.co/datasets/gossminn/wikibooks-cookbook/resolve/{WIKIBOOKS_REVISION}/recipes_parsed.json"
WIKIBOOKS_SHA256 = "e41fdc713ea3b1ae74437fcaa783274161664926ba5f8f4769905b22879bc073"

# Git checks the content against the commit id, so this needs no checksum of its own.
PUBLIC_DOMAIN_REPO = "https://github.com/ronaldl29/public-domain-recipes"
PUBLIC_DOMAIN_REVISION = "cf36838fc221e70331652ca145e9c193bfaaca52"

USDA_URL = "https://fdc.nal.usda.gov/fdc-datasets/FoodData_Central_sr_legacy_food_csv_2018-04.zip"
USDA_SHA256 = "b80817294b8850530aaedf2e515c02593b1824f763a0ff356e5c2081643e6fd0"


@dataclass
class RawRecipe:
    key: str  # stable across versions of the library
    title: str
    source_name: str
    source_url: str
    category: str
    lines: list[str]
    steps: list[str]
    servings: int | None = None
    minutes: int | None = None
    ingredients: list = field(default_factory=list)  # filled by clean.parse_line
    kind: str = "meal"


def _download(url: str, sha256: str, target: Path) -> None:
    if not target.exists():
        target.parent.mkdir(parents=True, exist_ok=True)
        with urllib.request.urlopen(url, timeout=60) as response:
            target.write_bytes(response.read())
    if hashlib.sha256(target.read_bytes()).hexdigest() != sha256:
        raise SystemExit(f"{target} is not the expected file. Delete it and run again.")


def download_all(data: Path) -> None:
    _download(WIKIBOOKS_URL, WIKIBOOKS_SHA256, data / "wikibooks" / "recipes_parsed.json")

    usda = data / "usda"
    _download(USDA_URL, USDA_SHA256, usda / "sr_legacy.zip")
    if not list(usda.glob("*/food.csv")):
        with zipfile.ZipFile(usda / "sr_legacy.zip") as archive:
            archive.extractall(usda)

    repo = data / "public-domain-recipes"
    if not (repo / "content").exists():
        repo.mkdir(parents=True, exist_ok=True)
        for args in (
            ["init", "-q"],
            ["fetch", "-q", "--depth", "1", PUBLIC_DOMAIN_REPO, PUBLIC_DOMAIN_REVISION],
            ["checkout", "-q", PUBLIC_DOMAIN_REVISION, "--", "content"],
        ):
            subprocess.run(["git", "-C", str(repo), *args], check=True)


_FRACTIONS = {"¼": ".25", "½": ".5", "¾": ".75", "⅓": ".33", "⅔": ".67"}
_DURATION = re.compile(r"(\d*\.?\d+)(?:\s*(?:-|–|to)\s*(\d*\.?\d+))?\s*(day|hour|hr|h\b|min|m\b)", re.I)


def read_minutes(text: str | None) -> int | None:
    """Total minutes in "1 h 30 min" or "Prep: 10 minutesCooking: 5 minutes". A range gives its longer end."""
    text = text or ""
    for symbol, decimal in _FRACTIONS.items():
        text = text.replace(symbol, decimal)
    # Alternatives and stated totals: only one part of the text is the answer.
    total = re.search(r"total[^:]*:(.*)", text, re.I | re.S)
    text = total.group(1) if total else re.split(r"\bor\b|(?<=minutes)or\b", text)[0]
    minutes = 0.0
    for low, high, unit in _DURATION.findall(text):
        minutes += float(high or low) * {"d": 1440, "h": 60, "m": 1}[unit[0].lower()]
    return round(minutes) or None


def read_servings(text: str | None) -> int | None:
    """The first number, so "6–8" gives 6. Counts of pieces, like "36 cookies", are not servings."""
    match = re.match(r"\W*(?:about |approx\w*\.? |serves |makes )?(\d+)(?:\s*(?:-|–|to)\s*\d+)?\s*(.*)", text or "", re.I | re.S)
    if not match or not 1 <= int(match.group(1)) <= 24:
        return None
    rest = match.group(2).strip(" .").lower()
    return int(match.group(1)) if not rest or re.match(r"serving|person|people|portion|\(|adult|plate|bowl", rest) else None


def clean_text(text: str) -> str:
    text = re.sub(r"!\[[^\]]*\]\([^)]*\)", "", text)
    text = re.sub(r"\[([^\]]+)\]\([^)]*\)", r"\1", text)  # Markdown links keep their words
    text = re.sub(r"\[\d+\]|<[^>]+>|\*\*|__|`", "", text)
    return re.sub(r"\s+", " ", text).strip(" _*").strip()


def _present(lines) -> list[str]:
    return [text for text in map(clean_text, lines) if text]


_INGREDIENT_SECTION = re.compile(r"ingredient", re.I)
_STEP_SECTION = re.compile(r"procedure|preparation|instruction|process|direction|method", re.I)


def read_wikibooks(path: Path) -> list[RawRecipe]:
    recipes = []
    for record in json.loads(Path(path).read_text(encoding="utf-8")):
        data = record["recipe_data"]
        box = data.get("infobox") or {}
        lines, steps = [], []
        for line in data["text_lines"]:
            section = (line["section"] or "").strip()
            if _INGREDIENT_SECTION.match(section) and line["line_type"] != "p":
                lines.append(line["text"])
            elif _STEP_SECTION.match(section):
                steps.append(line["text"])
        page = data["url"].rsplit("Cookbook:", 1)[-1]
        recipes.append(RawRecipe(
            key=f"wikibooks:{page}",
            title=clean_text(data["title"]),
            source_name="Wikibooks",
            source_url=data["url"],
            category=(box.get("category") or "").rsplit(":", 1)[-1].split("&")[0].replace("_", " "),
            lines=_present(lines),
            steps=_present(steps),
            servings=read_servings(box.get("servings")),
            minutes=read_minutes(box.get("time")),
        ))
    return recipes


def _section(markdown: str, *names: str) -> str:
    for heading, body in re.findall(r"^## +(.+?)\s*\n(.*?)(?=^## |\Z)", markdown, re.M | re.S):
        if heading.lower().startswith(names):
            return body
    return ""


def read_public_domain(folder: Path) -> list[RawRecipe]:
    recipes = []
    for path in sorted(Path(folder).glob("*.md")):
        if path.name == "_index.md":
            continue
        _, front, body = path.read_text(encoding="utf-8").split("---", 2)
        title = re.search(r"^title:\s*(.+)$", front, re.M).group(1).strip().strip("\"'")
        tags = re.search(r"^tags:\s*(.+)$", front, re.M)
        intro = body.split("\n## ", 1)[0]
        servings = re.search(r"servings?\s*:\s*(.+)", intro, re.I)
        times = [read_minutes(t) or 0 for t in re.findall(r"(?:prep|cook)\w*\W* time\W*:\s*(.+)", intro, re.I)]
        recipes.append(RawRecipe(
            key=f"public-domain-recipes:{path.stem}",
            title=clean_text(title),
            source_name="Public Domain Recipes",
            source_url=f"https://publicdomainrecipes.com/{path.stem}/",
            category=re.sub(r"[\[\]'\"]", "", tags.group(1)) if tags else "",
            lines=_present(re.findall(r"^\s*[-*+]\s+(.+)", _section(body, "ingredient"), re.M)),
            steps=_present(re.findall(r"^\s*(?:\d+[.)]|[-*+])\s+(.+)", _section(body, "direction", "instruction", "method"), re.M)),
            servings=read_servings(servings and servings.group(1)),
            minutes=sum(times) or None,
        ))
    return recipes
