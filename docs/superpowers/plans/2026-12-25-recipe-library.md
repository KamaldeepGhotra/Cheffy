# Recipe Library Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Replace Gemini with a built-in library of about 3,000 real recipes matched to the kitchen, plus adding recipes from a link.

**Architecture:** An offline script turns open data into one small file that the app loads into its database. A single matching module and a single stock-allocation function serve ranking, groceries and cooking, so they cannot disagree. Ranking runs over a compact in-memory index.

**Tech Stack:** Python 3.12, FastAPI, SQLAlchemy 2.0, Alembic, React 18, Vite, Pytest, Vitest. Offline only: ingredient-parser-nlp 2.11.0, USDA FoodData Central.

**Spec:** [docs/superpowers/specs/2026-12-25-recipe-library-design.md](../specs/2026-12-25-recipe-library-design.md)

## Progress

All 10 tasks are done.

Changes made while building:
- `foods.csv` (hand-checked foods) replaces `corrections.csv`: automatic USDA matching was too often wrong.
- Servings: always "about 4" when not stated. Estimating from calories was worse (off by 2.4 on average, against 1.8).
- Recipes without stated servings show no nutrition, since a per-serving number would be a guess.
- With the 90% rule, about 250 of 3,078 recipes have nutrition (168 of them meals), so those filters return few results.
- Deleting a recipe is refused while any meal plan entry uses it, including past and cooked ones.
- Ingredient lines are previewed as they are typed, using the same `/recipes/preview` endpoint, with unclear ones highlighted.
- Editing keeps nutrition only while the ingredients are unchanged; it is rescaled when the servings change.
- "+ Add recipe" sits at the top of the Recipes tab, so it is also reachable while searching.

## Global Constraints

- Limits: 200 MB server memory, 3 MB library file, 60 KB compressed JavaScript, 200 ms for the Recipes tab. The only new server dependency is Alembic. No new frontend packages.
- `tools/library/` has its own `requirements.txt`; nothing in `backend/app` imports from it.
- Library filter: at least 3 ingredients, at least 2 steps, at least 80% of lines understood.
- Nutrition is stored only when at least 90% of non-staple ingredients have a known weight; otherwise it is null.
- High protein is at least 25 g a serving; lower calorie is at most 500 a serving.
- Wikibooks recipes show "From Wikibooks, CC BY-SA 4.0, adapted" with links to the page and licence.
- Recipe text is rendered as plain text, never HTML.
- `household_id` stays a request parameter. A recipe with a null `household_id` belongs to the library.
- Tests never use the network. No AI-authorship lines in commits.
- Local ports: API 8010, web 5180.

## Review Focus

1. One stock row wanted by two ingredients (chicken breast for both "chicken" and "chicken breast"): it is counted once. (Task 2)
2. A recipe with no usable amount for an ingredient: groceries and cooking neither crash nor invent a number. (Task 2)
3. Loading the library twice, or a newer file without a recipe that is on the plan: no duplicates, and the plan still works. (Task 5)
4. A link that redirects to a private address, or a name that resolves to one: refused before any request reaches it. (Task 8)
5. A page whose recipe data is a list, nested, or missing servings: read correctly, or opened in the form with the gap highlighted. (Task 8)

## File Structure

| File | Purpose |
|---|---|
| `backend/alembic/`, `alembic.ini` | migrations `0001` (today's schema) and `0002` |
| `backend/app/matching.py` | names, aliases, families, staples |
| `backend/app/stock.py` (**new**) | allocate stock to needs |
| `backend/app/library/` (**new**) | `library.json.gz`, `LICENCE.md`, loader, in-memory index |
| `backend/app/recipe_import.py`, `safe_fetch.py` (**new**) | read a page's recipe, fetch it safely |
| `backend/app/routers/recipes.py` | rewritten without Gemini |
| `tools/library/` (**new**) | offline build and its report |
| `frontend/src/pages/RecipesPage.jsx`, `components/RecipeSheet.jsx`, `RecipeForm.jsx` | replace `RecipeSearchPage.jsx` |

---

### Task 1: Migrations and new columns

**Files:** Create `backend/alembic.ini`, `backend/alembic/env.py`, `versions/0001_baseline.py`, `versions/0002_recipe_library.py`; Modify `models.py`, `main.py`, `requirements.txt`, `render.yaml`, `README.md`; Test `tests/test_migrations.py`

**Interfaces:** Produces on `Recipe`: `household_id: str | None`, `source_name`, `source_url`, `kind: str = "meal"`, `minutes: int | None`, `servings_estimated: bool = False`, `hidden: bool = False`, `copied_from_id: int | None`, `library_key: str | None` (unique). On `RecipeIngredient`: `raw_text`, `position: int = 0`, nullable `quantity` and `unit`.

- [x] **Step 1:** Tests: `test_upgrade_from_empty_matches_models` (`upgrade head`, then `alembic check`); `test_existing_database_keeps_its_data` (create the `0001` schema, insert a recipe, a plan entry and stock, `stamp 0001`, `upgrade head`; all remain and the recipe has `household_id == "roommates"`).
- [x] **Step 2:** Run. Expected: FAIL. Add `alembic==1.13.3`, write both migrations with `render_as_batch=True`, and remove `create_all` from startup. `raw_text` for existing rows is built from amount, unit and name. Run. Expected: PASS.
- [x] **Step 3:** `render.yaml` start command becomes `alembic upgrade head && python -m app.library load && uvicorn ...` (the loader arrives in Task 5). Commit: `Put the schema under Alembic and add recipe library columns`.

### Task 2: One matching rule and one stock allocation

**Files:** Modify `matching.py`, `recipe_ranking.py`, `routers/grocery.py`, `cooking.py`, `schemas.py`; Create `stock.py`; Test `test_matching.py`, `test_stock.py`, `test_grocery_router.py`, `test_cooking.py`

**Interfaces:** Produces
- `canonical(name: str) -> str`: normalized, qualifiers dropped (fresh, organic, boneless, skinless, large, kosher, unsalted), alias applied.
- `covers(stock_key: str) -> frozenset[str]`: the canonical keys that stock can serve. `satisfies(stock: str, needed: str) -> bool` is built on it.
- `is_staple(name: str) -> bool`; `related(stock_keys, needed) -> list[str]` for "you have chicken thigh".
- `allocate(rows: list[InventoryItem], needs: list[Need]) -> list[Allocation]`. `Need(name, quantity | None, unit | None)`; `Allocation(need, taken: list[tuple[InventoryItem, float]], short: float, unconvertible: list[InventoryItem])`. It changes nothing.
- `GroceryListResponse.check: list[GroceryLine]`; `GroceryLine.needed` and `unit` may be null.

- [x] **Step 1:** Table test for `satisfies`. True: chicken/chicken breast in both directions, cilantro/fresh coriander leaves, scallion/green onion, onion/red onion, basmati rice/rice, boneless chicken breast/chicken breast. False: chicken/chicken stock, tomato/tomato sauce, onion/green onion, potato/sweet potato, butter/peanut butter, milk/coconut milk, black pepper/bell pepper, chicken thigh/chicken breast.
- [x] **Step 2:** `allocate` tests: exact matches are served before family matches; 500 g of chicken breast against 400 g "chicken breast" and 400 g "chicken" leaves the second 300 g short; a need without an amount takes nothing; input rows are unchanged.
- [x] **Step 3:** Router tests: staples not in stock go to `check`, not `need`; a line without an amount appears without a number; cooking skips it; `test_ranking_groceries_and_cooking_agree` runs one recipe through all three.
- [x] **Step 4:** Run. Expected: FAIL. Implement, moving the grocery and cooking arithmetic into `allocate`. Every loop-fix test must still pass unchanged. Commit: `Match and allocate ingredients with one shared rule`.

### Task 3: Build the library, part one

**Files:** Create `tools/library/{requirements.txt,sources.py,clean.py,build.py,exclude.txt}`, `tools/library/tests/` with a fixture of about 30 real recipes

**Interfaces:** Produces `read_wikibooks(path)`, `read_public_domain(folder)`, `parse_line(text) -> Line(raw, name, quantity, unit)`, `is_usable(recipe) -> bool`, `drop_duplicates(recipes)`, `kind_of(recipe) -> "meal" | "side" | "bread" | "dessert" | "drink"`, all over one `RawRecipe` dataclass.

- [x] **Step 1:** Tests over the fixture: each source reads title, servings, time, lines, steps and link; the 80% rule at its boundary; duplicates across sources; categories to kinds; an excluded title is dropped. "8 oz (225 g) plain flour" becomes 225 g flour, "6–8" servings becomes 6, "1 h 30 min" becomes 90.
- [x] **Step 2:** Run. Expected: FAIL. Implement. `sources.py` downloads by fixed revision and stops on a checksum mismatch. Run. Expected: PASS.
- [x] **Step 3:** Run the build on the full data. Expected: 2,700 to 3,300 usable recipes. Read 40 random ones by hand and fix what is systematically wrong. Commit: `Build a clean recipe set from open sources`.

### Task 4: Nutrition and servings

**Files:** Create `tools/library/nutrition.py`, `corrections.csv`; Modify `build.py`; Test `tools/library/tests/test_nutrition.py`

**Interfaces:** Produces `grams(line) -> float | None`, `nutrition(recipe) -> Nutrition | None` for the whole recipe, `estimate_servings(recipe) -> tuple[int, bool]`.

- [x] **Step 1:** Tests: 1 lb is 453.6 g; 1 cup flour and 2 eggs use USDA portion weights; 89% weighed gives None and 90% gives numbers; staples do not count toward the 90%; "water" is corrected; stated servings are kept with `False`; unknown nutrition gives `(4, True)`.
- [x] **Step 2:** Run. Expected: FAIL. Implement, fitting the calories-per-serving divisor on recipes that state servings. Print the typical error; if the estimate is no better than always answering 4, use 4 and say so in the report.
- [x] **Step 3:** Check the 200 most used ingredients by hand and record fixes in `corrections.csv`. Commit: `Add nutrition and serving estimates to the library`.

### Task 5: Ship and load the library

**Files:** Create `backend/app/library/{__init__.py,__main__.py,load.py,LICENCE.md,library.json.gz}`; Test `tests/test_library_load.py`

**Interfaces:** Produces `load_library(db, path=DEFAULT) -> LoadResult(added, updated, hidden)`, and `python -m app.library load`.

- [x] **Step 1:** Tests with a small file: loading adds recipes with a null household; loading again adds none; a changed recipe updates in place and keeps its id; a missing one becomes `hidden` and its plan entry still lists; kitchen recipes are untouched.
- [x] **Step 2:** Run. Expected: FAIL. Implement with bulk inserts, creating each ingredient once. Run. Expected: PASS.
- [x] **Step 3:** Generate the real file. Expected: under 3 MB and loads in under 30 seconds. Commit: `Ship the recipe library`.

### Task 6: Recipes API without Gemini

**Files:** Create `backend/app/library/index.py`; Rewrite `routers/recipes.py`; Modify `schemas.py`, `routers/ingredients.py`; Delete `gemini_client.py`, `tests/test_gemini_client.py`, and the dependency and key everywhere; Test `tests/test_recipes_router.py`

**Interfaces:** Produces the `GET` endpoints of spec §10 and `DELETE /recipes/{id}`. `RecipeCard{id, name, kind, minutes, servings, servings_estimated, calories, protein, missing: list[str], uses: int, mine: bool}`. `/recipes/home` returns `{cook_now, small_shop, mine}`, or `{starter, mine}` for an empty kitchen. `RecipeOut` adds `steps: list[str]`, source fields, and `related` for each missing ingredient.

- [x] **Step 1:** Tests: sections split at 0 and 1 to 3 missing; staples never count as missing; a recipe using none of your stock is not suggested; desserts are searchable but not suggested; search matches titles and ingredients, title first; time, protein and calorie filters exclude recipes with unknown values; 24 a page; another household's recipe is a `404`; a library recipe cannot be deleted; a planned recipe gives `409`. Ingredient suggestions come only from common library names and the kitchen's own.
- [x] **Step 2:** Run. Expected: FAIL. Implement. The index holds only ids, titles, canonical keys, kind, time and nutrition, and loads on first use. Kitchen recipes are read per request.
- [x] **Step 3:** Run all tests. Measure `/recipes/home` with the real library and 40 stock items. Expected: under 200 ms. Commit: `Rank and search the library and remove Gemini`.

### Task 7: Recipes and Grocery pages

**Files:** Create `pages/RecipesPage.jsx`, `components/RecipeSheet.jsx`; Delete `RecipeSearchPage.jsx`; Modify `App.jsx`, `api.js`, `planState.js`, `pages/MealPlanPage.jsx`, `pages/GroceryListPage.jsx`, CSS; Test `api.test.js`

- [x] **Step 1:** API function tests (paths and parameters). Run. Expected: FAIL. Implement. Expected: PASS.
- [x] **Step 2:** Build the layout in spec §8.1. Search waits 250 ms after typing and ignores answers to older queries. Cards load details only when opened. The sheet shows numbered steps, "about 4" when estimated, nutrition or "Not enough detail for nutrition", and the source line. Planning behaves as it does today.
- [x] **Step 3:** The "+ add" form on Meal Plan offers your recipes and this week's, with search for the rest, since 3,000 options cannot go in one menu. Grocery shows the "Check you have" group, collapsed, outside "Bought everything".
- [x] **Step 4:** `npm test && npm run build`. Expected: PASS, at most 60 KB compressed. Commit: `Show the recipe library`.

### Task 8: Read a recipe from a link

**Files:** Create `safe_fetch.py`, `recipe_import.py`; Modify `routers/recipes.py`; Test `test_safe_fetch.py`, `test_recipe_import.py`

**Interfaces:** Produces `fetch_page(url: str) -> str`, raising `FetchError(message)`; `read_recipe(html: str, url: str) -> Draft | None`; `read_line(text: str) -> tuple[float | None, str | None, str]`; `POST /recipes/preview -> Draft`.

- [x] **Step 1:** Fetch tests with a fake resolver and transport: loopback, private, link-local, IPv6 and IPv4-mapped addresses refused; a public page redirecting to a private one refused; a fourth redirect, 2 MB plus one byte, a non-HTML type, another port and a slow server refused; the connection uses the address that was checked.
- [x] **Step 2:** Reading tests: a plain object, a list, `@graph`, `HowToStep` and `HowToSection`, yields of "4 servings", `["4", "4 servings"]` and none, durations like `PT1H30M`, broken JSON, no recipe, and HTML inside text turned into plain text. `read_line`: "1 1/2 cups rice", "½ tsp salt", "2-3 carrots, sliced", "500g beef", "salt to taste".
- [x] **Step 3:** Run. Expected: FAIL. Implement with the standard library and the existing `httpx`. Run. Expected: PASS. Commit: `Read recipes from links safely`.

### Task 9: Add, edit and delete your recipes

**Files:** Create `components/RecipeForm.jsx`, `recipeForm.js`, `recipeForm.test.js`; Modify `routers/recipes.py`, `pages/RecipesPage.jsx`, `components/RecipeSheet.jsx`; Test `test_recipes_router.py`

**Interfaces:** Consumes `Draft`. Produces `POST /recipes` and `PATCH /recipes/{id}` taking `{household_id, name, servings, minutes, ingredients: list[str], steps: list[str], source_url?}`. `PATCH` on a library recipe returns a new kitchen copy with `copied_from_id`.

- [x] **Step 1:** API tests: saving stores raw text, amounts and order; an edited library recipe leaves the original unchanged but hides it for that kitchen only; existing plan entries keep pointing where they did; only `http` and `https` source links are accepted; empty title or no ingredients is `422`.
- [x] **Step 2:** Form tests on pure functions: draft to fields and back, and which lines need attention. Run. Expected: FAIL. Implement. Expected: PASS.
- [x] **Step 3:** Build the flow in spec §8.2: link, "Type it in", review, save, with a clear message when a page cannot be read. Unsaved text survives a failed save. Commit: `Add recipes from a link or by hand`.

### Task 10: Check it for real

- [x] **Step 1:** Back up `backend/cheffy.db`, then `alembic stamp 0001 && alembic upgrade head` and load the library. Confirm the 10 recipes, the plan and the inventory are intact.
- [x] **Step 2:** On a copy, walk it at 390 px and 1280 px: the five kitchens from spec §2, search and filters, plan, shop, cook, undo, add by hand, edit, delete, server stopped. Then try three real recipe links and report which work.
- [x] **Step 3:** Measure every limit in spec §1.1 and put the numbers in the README, with sources and licences. Commit: `Document the recipe library`.

## Left for later

From the final review. None blocks local use.

- Editing a copy of an "about 4" recipe turns the guess into "serves 4".
- Absurd input (thousands of digits, stray control characters) gets a server error instead of a message.
- A very slow DNS server can hold a link request past the 10-second limit.
- A few obsolete IPv6 ranges are not refused. No way to reach anything through them was found.
- A link that fails has to be pasted again.
- A failed search in the Meal Plan "+ add" form keeps saying "Searching…" under the error.
- USDA is credited in the README and licence file, not in the app.
- Before hosting: two people cooking at the same moment on Postgres can take stock twice.
