# Weekly Loop Fixes Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Make portions, grocery amounts, inventory and week selection correct enough to run a real week of cooking.

**Architecture:** Unit conversion becomes a small pure layer in `units.py` that the grocery list and the new cook action share. Cooking is recorded on the meal plan entry together with exactly what it subtracted, so it can be undone. The selected week moves up to `App.jsx`, and "planned" is always derived from the server's plan rather than page memory.

**Tech Stack:** Python 3.12, FastAPI, SQLAlchemy 2.0, React 18, Vite, Pytest, Vitest.

**Spec:** [docs/superpowers/specs/2026-12-25-weekly-loop-fixes-design.md](../specs/2026-12-25-weekly-loop-fixes-design.md)

## Global Constraints

- Convert weight to weight and volume to volume only. Cup is US, 236.588 ml. Every other unit converts only to itself.
- Stock of at least 99% of the need counts as enough.
- Quantities must be greater than 0 on add and edit.
- Keep `household_id` parameters and the name-based `assigned_to`; the accounts work replaces them later.
- Do not touch the Gemini code; the recipe library replaces it later.
- Every loading view has loading, empty and error states; every action shows it is busy and reports failure.
- No AI-authorship lines in commits, comments or PRs (existing repo rule).
- Ports 8000 and 5173 on Kam's machine belong to another Docker app. Use API port 8010 and web port 5180, with `ALLOWED_ORIGINS=http://localhost:5180` and `VITE_API_URL=http://localhost:8010`.
- Run backend tests from `backend/` with `.venv/bin/python -m pytest -q`, frontend tests from `frontend/` with `npm test`.

## Review Focus

1. "Cooked it" tapped twice, or on two phones: stock is subtracted once and the second call gets `409`. (Task 5)
2. Stock edited or deleted between cooking and undo: undo adds back the recorded amount without failing. (Task 5)
3. One recipe listing the same ingredient in two units (200 g and 1 lb): it becomes one grocery line. (Task 4)
4. Earlier meals needing more than is in stock: the reservation stops at zero and never inflates the later week. (Task 4)
5. An inventory row edited to a unit that another row already uses: the rows merge instead of duplicating. (Task 3)

## File Structure

| File | Change |
|---|---|
| `backend/app/units.py` | conversion |
| `backend/app/models.py`, `schemas.py` | cooked columns, new fields and validation |
| `backend/app/cooking.py` | **new**: subtract and restore stock |
| `backend/app/routers/{inventory,grocery,meal_plan}.py` | edit, netting, cook endpoints |
| `frontend/src/week.js`, `planState.js` (**new**) | week label, planned lookup |
| `frontend/src/components/WeekNav.jsx` (**new**), `week-nav.css` (**new**) | shared week control |
| `frontend/src/App.jsx`, `api.js`, `pages/*` | use the above |

---

### Task 1: Environment

- [ ] **Step 1:** `cd backend && /opt/homebrew/bin/python3.12 -m venv .venv && .venv/bin/pip install -r requirements.txt`, then `.venv/bin/python -m pytest -q`. Expected: 130 passed. Nothing to commit; `.venv` is ignored.

### Task 2: Unit conversion

**Files:** Modify `backend/app/units.py`; Test `backend/tests/test_units.py`

**Interfaces:** Produces
- `to_base(quantity: float, unit: str) -> tuple[str, float]`: `("mass", grams)`, `("volume", ml)` or `(unit, quantity)`.
- `from_base(amount: float, unit: str) -> float`: the inverse for that unit.

Both normalize the unit first.

- [ ] **Step 1:** Add tests:

```python
@pytest.mark.parametrize(("quantity", "unit", "kind", "amount"), [
    (2, "lb", "mass", 907.18474), (1, "oz", "mass", 28.349523), (1.5, "kg", "mass", 1500),
    (1, "cup", "volume", 236.588), (1, "tbsp", "volume", 14.7868), (1, "tsp", "volume", 4.92892),
    (2, "litres", "volume", 2000), (3, "cloves", "clove", 3), (1, "pinch", "pinch", 1),
])
def test_to_base(quantity, unit, kind, amount):
    got_kind, got = to_base(quantity, unit)
    assert got_kind == kind
    assert got == pytest.approx(amount, rel=1e-4)

def test_from_base_round_trips():
    for unit in UNIT_VOCABULARY:
        assert from_base(to_base(2.5, unit)[1], unit) == pytest.approx(2.5)
```

- [ ] **Step 2:** Run. Expected: FAIL on import. Implement with one factor table, then run. Expected: PASS.
- [ ] **Step 3:** Commit: `Convert between weight units and between volume units`.

### Task 3: Editing inventory

**Files:** Modify `backend/app/schemas.py`, `backend/app/routers/inventory.py`; Test `backend/tests/test_inventory_router.py`

**Interfaces:** Produces `PATCH /inventory/{id}` with body `{quantity?: float > 0, unit?: str}`, at least one required, returning `200 InventoryItemOut`; `404` for an unknown id. `InventoryItemCreate.quantity` must be greater than 0.

- [ ] **Step 1:** Add tests using the file's existing `add` helper:
  - `test_patch_changes_quantity_and_unit`: 1 each to `{"quantity": 2, "unit": "pounds"}` returns 2 and `lb`.
  - `test_patch_to_a_unit_already_in_use_merges`: rows 1 lb and 200 g; patch the `lb` row to `{"quantity": 100, "unit": "g"}`; the list has one row, 300 g.
  - `test_non_positive_quantities_are_rejected`: 0 and -3 give `422` on both POST and PATCH.
  - `test_patch_empty_body_is_422_and_unknown_id_is_404`.
  - `test_blank_name_is_422`: POST with `"  "`. It is a 500 today.
- [ ] **Step 2:** Run. Expected: FAIL. Implement; on a merge keep the row already using that unit and delete the edited one. Run. Expected: PASS.
- [ ] **Step 3:** Commit: `Let inventory amounts be corrected and reject non-positive ones`.

### Task 4: Grocery list that converts, reserves and skips cooked meals

**Files:** Modify `backend/app/models.py`, `backend/app/schemas.py`, `backend/app/routers/grocery.py`; Test `backend/tests/test_grocery_router.py`

**Interfaces:**
- Consumes: `to_base`, `from_base`.
- Produces: `MealPlanEntry.cooked_at` (`DateTime`, nullable) and `cooked_deductions` (`JSON`, nullable). `GroceryLine.also_have: list[StockNote] = []` with `StockNote{quantity: float, unit: str}`. `GET /grocery-list` takes an optional `current_week: date`.

- [ ] **Step 1:** Add tests. Recipes serve 4 and are planned at 4 unless stated:
  - `test_pounds_on_hand_cover_grams_needed`: 2 lb against 800 g; the line is in `have`, `need` is empty.
  - `test_shortfall_is_in_the_recipe_unit`: 1 lb against 800 g; need is about 346.4 `g`.
  - `test_within_one_percent_is_enough`: 2 lb against 910 g is `have`; against 930 g is `need`.
  - `test_same_ingredient_in_two_units_is_one_line`: 200 g plus 1 lb, nothing on hand; one line of about 653.6 `g`.
  - `test_uncomparable_stock_is_noted`: 1 bag rice against 2 cup; need 2 cup with `also_have == [{"quantity": 1, "unit": "bag"}]`.
  - `test_cooked_meals_are_not_bought_for`: an entry with `cooked_at` set yields empty lists.
  - `test_later_week_reserves_stock_for_earlier_uncooked_meals`: 800 g on hand, the meal planned this week and next. Next week with `current_week` set to this week needs 800 g. With this week's entry cooked and stock untouched, next week needs nothing.
  - `test_reservation_stops_at_zero`: 100 g on hand, 800 g needed each week; next week needs 800 g, not 1500 g.
  - `test_past_uncooked_meals_reserve_nothing`: an entry before `current_week` has no effect.
- [ ] **Step 2:** Run. Expected: FAIL. Implement by keying need and stock on `(ingredient_id, kind)` in base amounts. Each line keeps the unit of the first recipe that needs it, in meal plan entry id order. Reservations cover uncooked entries with `current_week <= week_start < requested week`; no `current_week` means no reservation. `POST /grocery-list` keeps working through the same function.
- [ ] **Step 3:** Run all backend tests. Expected: PASS. Commit: `Net groceries across units and keep stock for earlier meals`.

### Task 5: Cooked it

**Files:** Create `backend/app/cooking.py`; Modify `backend/app/schemas.py`, `backend/app/routers/meal_plan.py`; Test `backend/tests/test_cooking.py`

**Interfaces:**
- Consumes: `to_base`, `from_base`, the cooked columns.
- Produces:
  - `deduct_stock(db, entry: MealPlanEntry) -> tuple[list[dict], list[str]]`: the deductions, and ingredient names to check by hand. Does not commit.
  - `restore_stock(db, entry: MealPlanEntry) -> None`. Does not commit.
  - `POST /meal-plan/{id}/cook -> 200 {"entry": MealPlanEntryOut, "check": list[str]}`; `409` if already cooked.
  - `DELETE /meal-plan/{id}/cook -> 200 MealPlanEntryOut`; `409` if not cooked.
  - `MealPlanEntryOut.cooked_at: datetime | None`. `PATCH` of `servings` on a cooked entry returns `409`.

A deduction is `{"ingredient_id", "unit", "quantity", "added_date"}`, with the unit being the inventory row's own and the date an ISO string.

- [ ] **Step 1:** Add tests:
  - `test_cook_subtracts_scaled_amounts_in_the_stock_unit`: 2 lb on hand; an 800 g recipe serving 4, planned at 2, leaves about 1.118 lb.
  - `test_cook_uses_several_rows`: 1 lb and 500 g against 800 g; about 153.6 g in total remains.
  - `test_cook_stops_at_zero_and_removes_the_row`: 100 g against 800 g removes the row.
  - `test_uncomparable_stock_is_left_and_reported`: 1 bag rice against 2 cup; the row is unchanged and `check == ["rice"]`. An ingredient with no stock at all is not reported.
  - `test_undo_restores_inventory_exactly`: compare `(ingredient_id, unit, quantity, added_date)` before and after, including a row that reached zero.
  - `test_undo_after_stock_changed`: after cooking, delete one row and edit another; undo adds the recorded amounts to what is there now.
  - `test_cooking_twice_is_409_and_subtracts_once`, `test_undo_when_not_cooked_is_409`, `test_servings_are_locked_while_cooked`.
- [ ] **Step 2:** Run. Expected: FAIL. Implement. Claim the entry first with `UPDATE ... SET cooked_at WHERE id = ? AND cooked_at IS NULL` and return `409` when no row changed, so two phones cannot both subtract. Use oldest stock first. Remove rows below 1e-6. Round restored quantities to 6 decimals.
- [ ] **Step 3:** Run all backend tests. Expected: PASS. Commit: `Take cooked meals out of inventory, with undo`.

### Task 6: One selected week, and the Grocery page

**Files:** Create `frontend/src/components/WeekNav.jsx`, `frontend/src/components/week-nav.css`; Modify `frontend/src/App.jsx`, `week.js`, `api.js`, `pages/GroceryListPage.jsx`, `pages/MealPlanPage.jsx`, `pages/plan.css`; Test `week.test.js`, `api.test.js`

**Interfaces:** Produces
- `planLabel(weekStart: Date, today = new Date()) -> string`: `"Plan this week"` or `"Plan for week of Jan 4"`.
- `<WeekNav weekStart onChange />`, taking the markup and `.week-nav` rules from the Meal Plan page.
- Every page receives `weekStart: Date` and `onWeekChange(Date)`.
- `getWeekGroceryList({ householdId, weekStart, currentWeek })`.

- [ ] **Step 1:** Add tests: `planLabel` for the current week and for Monday Jan 4 2027 (built with `formatDay`, so the test does not depend on locale), and that `currentWeek` is sent as `current_week`. Run. Expected: FAIL.
- [ ] **Step 2:** Implement. `App` owns `weekStart`, starting at `startOfWeek(new Date())`. The Grocery page shows `WeekNav`, reloads when the week changes, and ignores a response for a week no longer selected. A line with `also_have` shows "you have 1 bag". The empty text becomes "Nothing to buy for this week. Plan some meals on the Recipes tab."
- [ ] **Step 3:** `npm test && npm run build`. Expected: PASS. Commit: `Share the selected week across tabs`.

### Task 7: Recipes page plans full portions and remembers

**Files:** Create `frontend/src/planState.js`, `frontend/src/planState.test.js`; Modify `frontend/src/pages/RecipeSearchPage.jsx`

**Interfaces:** Produces `plannedEntry(entries: Entry[], recipeId: number) -> Entry | null`: the first uncooked entry for that recipe.

- [ ] **Step 1:** Test `plannedEntry`: finds a match with and without a day, returns null for no match, and skips cooked entries. Run. Expected: FAIL. Implement. Expected: PASS.
- [ ] **Step 2:** In the page, replace the `planned` state with the selected week's entries from `getMealPlan`. Add `WeekNav`, label the button with `planLabel`, and send `recipe.servings`. Keep the button disabled until the entries have loaded; if they fail to load, show the error banner with Retry. "Undo" deletes the entry `plannedEntry` returned. Changing the week must not trigger a new Gemini suggestion.
- [ ] **Step 3:** `npm test && npm run build`. Expected: PASS. Commit: `Plan whole recipes and show what is already planned`.

### Task 8: Meal Plan page

**Files:** Modify `frontend/src/pages/MealPlanPage.jsx`, `frontend/src/pages/plan.css`, `frontend/src/api.js`; Test `frontend/src/api.test.js`

**Interfaces:** Consumes Task 5's endpoints. Produces `cookMealPlanEntry(entryId)` and `uncookMealPlanEntry(entryId)`.

- [ ] **Step 1:** Test that the two functions send `POST` and `DELETE` to `/meal-plan/7/cook`. Run. Expected: FAIL. Implement. Expected: PASS.
- [ ] **Step 2:** Pull the servings stepper out as a local component and use it on tray cards too. A tray card becomes a `div` holding the select button and the stepper, since buttons cannot nest.
- [ ] **Step 3:** The "+ add" form starts with the chosen recipe's `servings` and updates when the recipe changes. "Already planned" matching ignores cooked entries.
- [ ] **Step 4:** Tray and scheduled meals get a **Cooked it** button. Cooked meals show "Cooked ✓" and **Undo**, with the stepper disabled. A non-empty `check` shows "Check these yourself: rice" until dismissed. A cooked meal without a day stays in the tray but cannot be selected for scheduling.
- [ ] **Step 5:** `npm test && npm run build`. Expected: PASS. Commit: `Mark meals cooked and set portions before choosing a day`.

### Task 9: Edit amounts on the Inventory page

**Files:** Modify `frontend/src/pages/InventoryPage.jsx`, `frontend/src/pages/inventory.css`, `frontend/src/api.js`; Test `frontend/src/api.test.js`

**Interfaces:** Consumes `PATCH /inventory/{id}`. Produces `updateInventoryItem(itemId, { quantity, unit })`.

- [ ] **Step 1:** Test that it sends `PATCH /inventory/3` with both fields. Run. Expected: FAIL. Implement. Expected: PASS.
- [ ] **Step 2:** Tapping an amount opens a number input and a unit select (`UNITS`, plus the row's own unit if it is not listed) with Save and Cancel. Save is disabled unless the number is above 0. Reload the list after saving, because rows can merge.
- [ ] **Step 3:** `npm test && npm run build`. Expected: PASS. Commit: `Edit inventory amounts in place`.

### Task 10: Walk a real week

**Files:** Modify `README.md`

- [ ] **Step 1:** Copy `backend/cheffy.db` to `backend/cheffy.before-loop-fixes.db` (ignored by git), then add the two new columns to `cheffy.db` with `ALTER TABLE`. Its 10 recipes must still be there.
- [ ] **Step 2:** Start both servers on ports 8010 and 5180. In a phone-sized browser (390 px): add 2 lb chicken thigh; plan a recipe and confirm it lists full portions; switch tabs and confirm it still says Planned; plan it for next week too; confirm next week's list reserves this week's chicken; cook, undo and compare inventory; edit an amount. Repeat the main screens at 1280 px and check the browser console for errors.
- [ ] **Step 3:** Stop the API and confirm each page shows an error with Retry.
- [ ] **Step 4:** Update the README: the venv commands, and how to run on other ports. Run both test suites. Commit: `Document running Cheffy on other ports`.
