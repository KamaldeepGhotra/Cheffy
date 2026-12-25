# Recipe Library: Design

**Status:** approved, 2026-12-25, with the request to keep it lightweight (§1.1). Follows the [weekly loop fixes](2026-12-25-weekly-loop-fixes-design.md) and comes before [accounts and kitchens](2026-09-15-accounts-kitchens-onboarding-design.md).

## 1. Why

Cheffy gets every recipe from Gemini. That needs a key, has a daily limit shared by all users, and produces recipes nobody has cooked. Kam wants real recipes from a database, matched against the kitchen, with nutrition, at no running cost, in an app worth showing on a resume.

**Goals**
- Open Recipes and see real dishes ranked by what is in the kitchen, instantly and without a key.
- Search by dish or ingredient, and filter by time and nutrition.
- Add any recipe from a link, or by typing it in.
- Remove Gemini completely.

**Must not happen:** republishing recipes we have no right to, guessed numbers shown as facts, or a grocery list that disagrees with the match score.

### 1.1 Lightweight, in numbers

| | Limit |
|---|---|
| New server dependencies | Alembic only; `google-generativeai` and what it pulls in are removed |
| Server memory with the library loaded | 200 MB |
| Library file in the repository | 3 MB |
| Frontend download | 60 KB compressed JavaScript (53 KB today), no new packages |
| Recipes tab response from the API | 200 ms on Kam's machine |

Heavy work (the ingredient parser, USDA data) happens once on a developer's machine and never ships.

## 2. What the data test showed

| | |
|---|---|
| Recipes read (Wikibooks 3,895, Public Domain Recipes 447) | 4,342 |
| Usable and unique | about 3,000 |
| Likely meals | about 1,900 |
| Meals that state servings | 852 |
| Ingredient lines with an amount | 73% |
| Lines matched to a USDA food | 91%, with roughly 1 in 10 of a small sample wrong |

The library is broad but thin on everyday dinners: ground beef, tomato and pasta gave no recipe with two or fewer missing ingredients. Adding from a link exists to fill that gap.

## 3. Approaches

| Approach | Trade-off |
|---|---|
| A. Open library only | Simplest, but often runs out of weeknight ideas. |
| **B. Open library plus "add from a link" (chosen by Kam)** | People add the dinners they already like. Needs careful fetching. |
| C. Open library plus Gemini for gaps | Fills any gap, but keeps the key and the limits. |

## 4. Sources and licences

- **Wikibooks Cookbook**, CC BY-SA 4.0. Every recipe shows "From Wikibooks, CC BY-SA 4.0, adapted" with links to the page and the licence.
- **Public Domain Recipes**, Unlicense. Credited with a link as a courtesy.
- **USDA FoodData Central**, public domain, credited on an About page.
- **Recipes added from a link** are visible only to the kitchen that added them, always link back, and never enter the shared library, the demo or the repository.

## 5. Building the library

A script in `tools/library/` runs on a developer's machine, never on the server. It downloads pinned versions of the sources, checks their checksums, and writes one compressed file. That file is committed with its own licence notice, so any deployment gets the same library. `python -m app.library load` puts it in the database and is safe to run again.

Steps, each a separate tested function:

1. **Read** both sources into one shape: title, category, time, servings, ingredient lines, steps, source link.
2. **Parse** each line with `ingredient-parser-nlp`, always keeping the original text.
3. **Filter.** Keep recipes with at least 3 ingredients, at least 2 steps, and 80% of lines understood. A reviewed exclusion list removes unsafe or unsuitable entries.
4. **Remove duplicates** by title and ingredients.
5. **Label** as meal, side or sauce, bread, dessert, or drink.
6. **Match to USDA** foods. A corrections file fixes known mistakes, such as water matching water spinach.
7. **Calculate** nutrition and estimate missing servings (§6).

The script prints a report with the same numbers as §2, so a change that makes the data worse is visible.

## 6. Nutrition and servings

- Calories, protein, fat and carbs per serving. Volumes and counts become grams through USDA portion weights.
- **Shown only when at least 90% of the non-staple ingredients have a known weight**, and labelled "estimated". Otherwise: "Not enough detail for nutrition." A recipe added from a link shows the nutrition its page states, if any; the server does no USDA matching.
- Filters are factual: high protein (at least 25 g a serving) and lower calorie (at most 500 a serving). The app never calls a recipe healthy or unhealthy.
- **Missing servings** are estimated from total calories, with the divisor fitted on the recipes that do state servings. With too little nutrition data the estimate is 4. Either way the app shows "about 4".

## 7. Matching

One function, `satisfies(stock, needed)`, decides whether an ingredient on hand covers one a recipe needs. Ranking, the grocery list and "Cooked it" all use it, so they always agree.

- The same ingredient, or a listed alias: cilantro and coriander leaves, scallion and green onion.
- Within a listed family, a specific item covers a general need and the reverse: chicken breast and "chicken" cover each other. Families are a short hand-written list (chicken cuts, onion colours, rice types, pasta shapes and so on), so "onion" never covers "green onion".
- Never across products: chicken does not cover chicken stock, tomato does not cover tomato sauce.
- Different cuts do not cover each other, but the recipe shows "you have chicken thigh".

**Staples** (salt, pepper, water, oil, sugar, flour, common dried spices) come from a fixed list. They do not lower the match score. On the grocery list, staples not in inventory go in a separate "Check you have" group.

**Lines with no amount** ("parsley to serve") count for matching, appear on the grocery list without a number, and are skipped by "Cooked it".

## 8. The app

### 8.1 Recipes tab

```
[ Search dishes or ingredients        ]
[ Under 30 min ] [ High protein ] [ More ]

Cook now                    (nothing missing)
[ card ] [ card ]
Worth a small shop          (1 to 3 missing)
[ card ] [ card ]
Your recipes                [ + Add recipe ]
[ card ] [ card ]
```

- Desserts, drinks, breads and sauces appear in search but not in the first two sections.
- Order: fewest missing, then most of your kitchen used. A recipe must use at least one non-staple item you have.
- With an empty kitchen, the first two sections are replaced by a prompt to add inventory and a mixed selection.
- The recipe sheet adds numbered steps, time, nutrition, source and licence.
- "Get ideas" and the candidate cards go away.

### 8.2 Add recipe

1. Paste a link, or choose "Type it in".
2. The API fetches the page and reads its standard recipe data (schema.org `Recipe`). A small line reader of our own splits amount, unit and name; the heavy parser stays out of the server.
3. A review form shows title, servings, ingredient lines and steps, with anything unclear highlighted. Nothing is saved until **Save**.
4. If the page has no recipe data or refuses the request, the app says so and opens the same form empty. It never works around a paywall or a block.

A kitchen can edit and delete its own recipes. Editing a library recipe saves a copy for that kitchen, which replaces the original in its lists. A deleted recipe that is on the plan must be removed from the plan first.

### 8.3 Fetching links safely

The server opens addresses people type, so it must not be usable to reach private systems:

- `http` and `https` only, on standard ports.
- Every resolved address must be public, checked again on each redirect (at most 3), and the connection goes to the address that was checked.
- 10-second limit, 2 MB limit, HTML only, no cookies.
- Text is stored and shown as plain text, never as HTML.

## 9. Data model

Alembic arrives with this work instead of with accounts. `0001` is the current schema, and existing databases are stamped with it. `0002` adds:

| Table | Change |
|---|---|
| `recipes` | `household_id` (null means library), `source_name`, `source_url`, `kind`, `minutes`, `servings_estimated`, `hidden`, `copied_from_id`, `library_key` (unique, keeps loading repeatable) |
| `recipe_ingredients` | `raw_text`, `position`; `quantity` and `unit` become nullable |

Kam's 10 existing recipes become kitchen recipes. Nothing is deleted. Library recipes missing from a newer file are hidden rather than deleted, since they may be on a plan.

## 10. API

```
GET    /recipes?q=&max_minutes=&nutrition=&kind=&page=   ranked results, 24 a page
GET    /recipes/home                                     the three sections
GET    /recipes/{id}                                     full recipe
POST   /recipes/preview   {url} or {text fields}         parsed, not saved
POST   /recipes           PATCH /recipes/{id}   DELETE /recipes/{id}
```

Lists carry only what a card shows. Ranking runs in Python over a compact index of the library held in memory, which behaves the same on SQLite and Postgres. Target: under 200 ms for 3,000 recipes on Kam's machine.

`household_id` stays a request parameter until accounts replace it.

## 11. Removing Gemini

Delete `gemini_client.py`, its tests, the search and suggest endpoints, the dependency, `GEMINI_API_KEY` from all configuration, and the related browser storage. This happens in the same change that makes the library usable, so there is never a version without recipes. The accounts design then loses its AI limits (§6.3).

## 12. Testing

- Each build step, using a small fixture of about 30 real recipes, including messy ones.
- `satisfies` as a table of pairs that must and must not match.
- Agreement: anything ranked as on hand is never under "Need to buy" for lack of a match, and is what "Cooked it" subtracts.
- Known kitchens return sensible results, for example the five from the data test.
- Link safety: private addresses, redirects to them, oversized pages, wrong content types and slow servers are refused. Tests never use the network.
- Migration keeps the 10 recipes and the current plan and inventory.
- Page tests for the review form, plus a browser walk on phone and desktop.

## 13. Out of scope

Photos, search by meaning, learning your taste, editable staples, ratings, sharing recipes between kitchens, and allergy claims of any kind. Search by meaning and taste ranking are the intended next step.

## 14. Risks

- **Wrong USDA matches** give wrong nutrition. The coverage rule does not catch these; the corrections file and a hand check of the 200 most used ingredients do.
- **Our line reader is simpler than the parser**, so it will misread some lines from links. The review form exists to catch those.
- **Some sites block automated requests.** Typing the recipe in is always available.
- **Quality varies.** The library is written by volunteers. A person can hide a recipe only by editing or not choosing it; a hide button may be worth adding after real use.

## 15. Calls made while writing, for Kam to check

1. The built library file is committed to the public repository. Its licences allow that, and it keeps deployments simple.
2. "Type it in" is included, because the link reader needs the same form as its fallback.
3. Staples get their own grocery group, so real recipes do not fill the list with salt and oil.
4. Alembic moves forward from the accounts work, because SQLite cannot make a column nullable by hand safely.
5. Nutrition needs 90% of ingredients weighed before it is shown.
