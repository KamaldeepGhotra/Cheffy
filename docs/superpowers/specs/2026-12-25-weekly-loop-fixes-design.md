# Weekly Loop Fixes: Design

**Status:** approved, 2026-12-25. Built first, before [accounts and kitchens](2026-09-15-accounts-kitchens-onboarding-design.md).

## Why

The weekly loop (stock, pick meals, shop, cook) runs end to end, but its numbers are wrong. A simulated week on a copy of the local data showed five problems, listed below. Kam wants to use the app weekly and show it on a resume; both need a grocery list that can be trusted.

**Not in scope:** cooking conversions that need density (cups of flour to grams), ignoring pantry staples in match scores, aisle grouping, recipe deletion, expiry dates.

## Approaches

| Problem | Considered | Chosen |
|---|---|---|
| Units | Convert everything through Gemini; a density table; same-kind conversion only | **Same-kind only** (weight to weight, volume to volume). Predictable, and it never guesses. |
| Inventory going down | Subtract when a day passes; an explicit button | **A "Cooked it" button.** Plans change, so a passing date proves nothing. |
| Duplicate plans | Forbid them in the database; make the page aware of the plan | **Make the page aware.** Cooking a dish twice in a week is legitimate. |

## 1. Portions

- Planning from the Recipes tab defaults to the recipe's full `servings`, not 1. The Meal Plan "+ add" form does the same and updates when another recipe is chosen.
- Meals in the "Planned, no day yet" tray get the same servings stepper that scheduled meals have.

## 2. Cooked it

- `meal_plan_entries` gains `cooked_at` (datetime, nullable) and `cooked_deductions` (JSON, nullable).
- `POST /meal-plan/{id}/cook` scales the recipe to the entry's servings and subtracts it from inventory, all in one transaction. A second call returns `409`.
  - Subtraction stops at zero, and a row that reaches zero is removed.
  - Stock in a unit that cannot be converted ("1 bag" against "2 cup") is left alone. The response lists those ingredients and the page shows "Check these yourself: rice".
- `DELETE /meal-plan/{id}/cook` undoes it by adding back exactly what `cooked_deductions` recorded.
- Cooked meals stay on the plan with a check mark and no longer count toward the grocery list. Their servings are locked until the cook is undone.
- `PATCH /inventory/{id}` accepts `quantity` and `unit`, so a wrong amount can be corrected in place.
- Quantities must be greater than 0 on both add and edit.

## 3. Unit conversion

- `units.py` gets a factor table. Weight: g, kg, oz, lb. Volume: ml, l, tsp, tbsp, cup (US, 236.6 ml). Everything else (each, clove, can, bag) converts only to itself.
- The grocery list nets need against stock per ingredient and kind of unit. Each line displays in the unit of the first recipe that needs it.
- Stock within 1% of the need counts as enough, so rounding never produces "buy 2 g".
- When there is stock in a unit that cannot be compared, the line stays under "Need to buy" with a note: "you have 1 bag".

## 4. Choosing the week

- The selected week moves from the Meal Plan page to `App.jsx`, and Recipes, Grocery and Meal Plan all use it. Recipes and Grocery get the same previous/next control. It starts on the current week at each load.
- The button names its target: "Plan this week", or "Plan for week of Jan 4".
- When a later week's grocery list is shown, stock is first reserved for uncooked meals from the current week up to that week. Otherwise the same chicken would be counted twice. Uncooked meals from past weeks are ignored.

## 5. No accidental duplicates

- The Recipes tab loads the selected week's plan and derives "Planned" from it, so the state survives switching tabs and reloading, and shows meals the other person planned.
- Deliberately cooking a dish twice is still possible through "+ add" on the Meal Plan tab.

## 6. Gemini stays as it is, for now

Cheffy will move to a recipe library of its own and drop Gemini, which is a separate design. Nothing in this work changes the Gemini code. Without a key, search and "Get ideas" report that the service is unavailable; everything else works.

## Rollout

There is no migration tool yet, so the local `cheffy.db` is copied as a backup and the two new columns are added to it by hand. Existing recipes and inventory are kept. The accounts work then puts the full schema, including these columns, under Alembic.

## Done when

- 2 lb of chicken on hand covers 800 g needed.
- Planning a 4-serving recipe lists the full recipe's ingredients.
- Cook, then undo, leaves inventory exactly as it was, including rows that had reached zero.
- The same meal planned for next week appears on that week's list, both before and after this week's is cooked.
- Switching tabs after planning still shows "Planned", and all existing tests pass.
