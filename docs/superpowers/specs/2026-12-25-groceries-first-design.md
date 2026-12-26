# Groceries First: Design

**Status:** approved, 2026-12-25. Where it conflicts with earlier designs, this one wins.

## Why

A new person's first job is to say what food they have. Today they land on random recipes, type every grocery, and must plan a meal before they can cook or shop. Recipe matches also can't be trusted: some recipes lost their main ingredient, and an amount nobody typed is saved as "1 each".

**Not in scope:** photos, barcode or receipt scanning, expiry dates, guessed cooking times, AI features, changes to accounts or sharing.

## The flow

Groceries, then Recipes, then cook or shop. The tabs are Recipes, Groceries, Shopping and Plan. The plan is an extra for people who want to look ahead.

## 1. Groceries

- An empty kitchen opens here. Every other kitchen opens on Recipes.
- Common items by aisle can be tapped on and off. A box accepts "1 lb chicken breast" and offers names that start with what was typed, common ones first. It works by keyboard and keeps the focus after adding.
- An amount is optional. Without one, the item is simply "have it". Nothing is made up.
- Cooking lowers amounts that are known. For the others it asks whether they are used up.

## 2. Basics

- Each kitchen has a list of things it always has. On at the start: salt and pepper, cooking oil, sugar, flour, baking powder and soda, cornstarch, vinegar, dried herbs and spices. Water is always there and isn't listed.
- Butter, olive oil, garlic and soy sauce are offered but off. Any other grocery can be made a basic.
- A basic never counts as missing, isn't part of the match, and isn't lowered by cooking.
- Olive oil covers "oil", but plain oil doesn't cover olive oil.
- The first visit shows one line about it, not a step.

## 3. Match

- The match is the ingredients on hand divided by the ingredients needed, without basics. It is shown as "80%" together with "You have 4 of 5".
- Amounts don't change it. With 1 lb of chicken and a recipe that needs 2 lb, the chicken counts, and the recipe says "Needs 2 lb, you have 1 lb". Nothing is said when units can't be compared or the amount isn't known.
- Three groups: "You have everything", "Nearly there" (60% and up), and "More recipes", which goes on to the end of the library. Within a group the higher match is first, then the recipe that uses more of the groceries.

## 4. Similar recipes

Recipes that are nearly the same dish fold under the best match as "3 more like this". The groups are proposed by a script and checked by hand, because automatic grouping also joined custard with coffee cake. Search folds them too. No recipe is deleted.

## 5. A recipe

"Cook this" and "Add missing to shopping" are always in view. "Plan for a day" is a smaller, third choice. Cooking without a plan takes groceries out and can be undone, just like cooking a planned meal.

## 6. Shopping

One list with three sources: things typed in, things a recipe was missing, and what this week's plan needs. Ticking food moves it into Groceries.

## Approaches

| Question | Considered | Chosen |
|---|---|---|
| Match | Count amounts; weigh main ingredients more; count ingredients | **Count ingredients.** People can check it by eye, and it doesn't force them to type amounts. |
| Basics | One fixed list; a list per kitchen | **Per kitchen.** The fixed list was never shown, and is wrong for someone. |
| Bad recipes | Leave them out; repair the import | **Repair the import.** The sources do list the ingredient; our reader dropped it. |
| Near duplicates | Delete; fold automatically; fold from a checked list | **Checked list.** |

## Build order

1. Ingredient names and the recipe import
2. Match, order and folding
3. Optional amounts, basics, the Groceries screen and the first visit
4. Cooking without a plan
5. Shopping list

Steps 3 and 5 change the database. New tables get row level security, and both are tested on Postgres.
