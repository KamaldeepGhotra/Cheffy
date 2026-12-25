# Accounts and Kitchens Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Google sign-in, a private kitchen for everyone, sharing by link, and a no-login demo, without losing existing data.

**Architecture:** The API verifies Supabase tokens and works out the kitchen from the signed-in person; no request names a kitchen. Every write locks that kitchen's row first. The browser uses only Supabase's sign-in package.

**Tech Stack:** Python 3.12, FastAPI, SQLAlchemy 2, Alembic, PyJWT, Postgres 16 in Docker for tests, React 18, Vite, `@supabase/auth-js`.

**Spec:** `docs/superpowers/specs/2026-09-15-accounts-kitchens-onboarding-design.md` (approved 2026-12-25). §7, §9 and §10 are not built.

**How it is built:** one agent inline, tests first, then one fresh reviewer for the whole branch, as last time. Branch: `kam/accounts-kitchens`. The first commit marks the spec approved, saves this plan as `docs/superpowers/plans/2026-12-25-accounts-kitchens.md` and deletes the outdated 2026-09-16 plan. The web app does not work on this branch between Task 3 and Task 8.

## Progress

All 10 tasks are done and reviewed. Real Google sign-in is still to be tried, once the dashboards are set up.

Changes made while building:
- New ingredients are inserted with `ON CONFLICT DO NOTHING`, in name order, instead of in a savepoint. Two recipes sharing new names could otherwise block each other.
- **Try again** on the start screen reloads the page. The sign-in package repeats a failed answer for about a minute.
- Requests wait for a database slot before taking a connection (`db_slot`). A burst of about 60 used to freeze the API for 30 seconds or more.
- Tokens may be up to 30 seconds ahead of the server's clock.
- The browser sends its own week with `GET /me`, so a demo's meals land in the week the visitor sees.
- `render.yaml` checks that the app can start before it migrates.

## Global Constraints

- Code says `household`; everything a person sees says "kitchen".
- Another kitchen's row returns `404`, never `403`. Every route except `/health` needs a valid token.
- Only `ES256` and `RS256` tokens; no setting turns sign-in off.
- Limits: 90 KB compressed JavaScript, 200 MB server memory, 200 ms recipe responses.
- New dependencies: `PyJWT[crypto]` and `@supabase/auth-js`, pinned. Nothing else.
- Tests never use the internet. Postgres tests run only when `TEST_DATABASE_URL` is set, and refuse any database not named `cheffy_test`, because they wipe it.
- Never open `backend/cheffy.db`, its backups, `cheffy_e2e.db` or `cheffy_v.db` for writing. Browser and migration checks set `DATABASE_URL` to a copy in the scratch folder.
- No AI-authorship lines in commits. Do not push, open a PR or deploy without asking.
- Ports: API 8010, web 5180.

## Review Focus

1. Someone joins your solo kitchen while you are joining another: nobody's things are deleted; you get `409` and are asked again. (Task 6)
2. A demo kitchen's hidden invite code is guessed: `404`, same as an unknown code. (Task 6)
3. Supabase is down: the app says so and keeps you signed in. (Tasks 1 and 8)
4. Google gives no name, or a very long one: the profile still works, cut to 50 characters. (Task 2)
5. Two browser tabs, one of which changed kitchens: the old tab's rows return `404` and nothing is written to the old kitchen. (Task 4)

## File Structure

- `backend/app/auth.py` (new): token check, and the `current_*` and `locked_household` dependencies
- `backend/app/kitchens.py` (new): create, join, leave and delete a kitchen; invite codes
- `backend/app/demo.py` (new): the sample kitchen and cleanup
- `backend/app/limits.py` (new): in-memory hourly limits
- `backend/app/routers/me.py`, `routers/households.py` (new): the §6.1 endpoints
- `backend/alembic/versions/0003_accounts.py` (new): tables, data conversion, row level security
- `backend/tests/conftest.py`: signing key, `make_kitchen`, `client_for`
- `backend/tests/postgres/` (new): tests that need real Postgres
- `frontend/src/session.js`, `invite.js` (new): sign-in client; invite codes
- `frontend/src/pages/SignInPage.jsx`, `components/ProfileMenu.jsx`, `components/JoinKitchen.jsx` (new)
- `frontend/src/me.js` (deleted)

---

### Task 1: Verify sign-in tokens

**Files:** Create `backend/app/auth.py`; modify `requirements.txt`, `tests/conftest.py`; test `tests/test_auth.py`

**Produces:** `User(id: str, name: str | None, email: str | None, is_anonymous: bool)` and `current_user(...) -> User`. Test helpers `make_token(user_id, **claims) -> str` and `client_for(user_id, **claims) -> TestClient`. `SUPABASE_URL` is read when `auth.py` is imported, and a missing value raises an error naming it.

- [ ] **Step 1:** Tests against a small test-only route. A valid ES256 token returns the user, with the name from `user_metadata.full_name`. These return `401`: no token, expired, no `exp`, wrong `aud`, wrong `iss`, signed by another key, HS256, garbage. `test_unreachable_keys_is_503`: `PyJWKClientConnectionError` gives `503` with "Can't check your sign-in right now. Try again."
- [ ] **Step 2:** Run `pytest tests/test_auth.py`. Expected: FAIL. Implement with one module-level `PyJWKClient`. Tests replace its key lookup, never the check itself. Run. Expected: PASS.
- [ ] **Step 3:** Commit: `Verify Supabase sign-in tokens`.

### Task 2: Kitchens, profiles and first sign-in

**Files:** Modify `models.py`, `schemas.py`, `main.py`; create `kitchens.py`, `routers/me.py`, migration `0003`; test `tests/test_me.py`

**Consumes:** `current_user`. **Produces:** models `Household` and `Profile` (spec §4.1); `new_invite_code() -> str`; `create_household(db, name, is_demo=False) -> Household`; `current_profile(...) -> Profile`; `current_household(...) -> Household`; `me_out(db, profile) -> MeOut`; `GET /me`, `PATCH /me`, `PATCH /households`. Test helper `make_kitchen(db, *user_ids, name="Kitchen") -> Household`.

- [ ] **Step 1:** Tests: the first `GET /me` creates one profile and "Kam's kitchen", and the second creates nothing. The name falls back to the part of the email before `@`, then "Cook"; a 200-character name is cut to 50. Renaming a person or kitchen trims spaces; empty or over 50 characters is `422`. Codes are 6 characters from the spec's alphabet, and a collision is retried.
- [ ] **Step 2:** Run. Expected: FAIL. Implement; `0003` creates the two tables for now. On a primary-key conflict, `current_profile` rolls back and re-reads. Run, including `test_upgrade_from_empty_matches_models`. Expected: PASS.
- [ ] **Step 3:** Commit: `Give everyone a profile and a kitchen on first sign-in`.

### Task 3: Move the data and scope every route

**Files:** Modify migration `0003`, `models.py`, `schemas.py`, all five existing routers, `library/index.py`; test `test_migrations.py`, `test_isolation.py` (new), and existing router tests

**Consumes:** `current_household`, `make_kitchen`, `client_for`. **Produces:** integer `household_id` on the three tables, nullable only on `recipes`; `MealPlanEntry.assigned_to_id`; meal plan bodies take `assigned_to_id`, and responses add `assigned_to_name`. No request or response contains `household_id`.

- [ ] **Step 1:** Migration test from a filled `0002` database with two household strings, a library recipe, an own recipe, an edited copy, stock, and a cooked and an uncooked meal. Afterwards there are two kitchens named "Our kitchen" with different codes, every row is in the right one, the library recipe still has null, `copied_from_id` and `cooked_deductions` are unchanged, and assignments are null. An empty database gets no kitchens.
- [ ] **Step 2:** `test_isolation.py`: `test_every_route_needs_a_token` walks `app.routes` and allows only `/health` and FastAPI's docs pages. For each route taking an id (inventory patch and delete; recipe get, patch and delete; meal plan patch, delete, cook and undo; planning a `recipe_id`), kitchen A gets `404` for B's row and B's row is unchanged. Inventory, meal plan, recipe home, search and groceries never show B's data. Assigning a meal to someone in B is `422`.
- [ ] **Step 3:** Run. Expected: FAIL. Extend `0003`: add integer columns, fill them, drop the old ones, rename. Downgrade raises "Restore the backup instead". On Postgres, enable row level security on every table, including `alembic_version`.
- [ ] **Step 4:** Take the kitchen from `current_household` in every router. Delete `POST /grocery-list` and `GroceryListRequest`, moving its tests to `GET /grocery-list` through meal plan entries. Convert the other tests to `client_for` without weakening what they check. Run all. Expected: PASS.
- [ ] **Step 5:** Commit: `Keep each kitchen's data to its members`.

### Task 4: Safe simultaneous changes, and private ingredient names

**Files:** Modify `auth.py`, `matching.py`, every route that writes, `routers/ingredients.py`; create `tests/postgres/conftest.py`, `test_schema.py`, `test_concurrency.py`; test `test_matching.py`, `test_ingredients_router.py`

**Consumes:** `current_profile`. **Produces:** `locked_household(...) -> Household`; `known_ingredients(db, household_id) -> Query`: names in at least 5 library recipes, plus this kitchen's inventory and own recipes; `resolve_or_create_ingredient(db, name, household_id, ...)`.

- [ ] **Step 1:** Name tests: a name used in six recipes of another kitchen is neither suggested nor used for typo matching; "chickenn" still finds the library's "chicken"; an exact name reuses the shared row whoever made it.
- [ ] **Step 2:** Postgres tests, using threads with separate sessions and a barrier. Start it with `docker run --rm -d --name cheffy-test-pg -e POSTGRES_PASSWORD=test -e POSTGRES_DB=cheffy_test -p 55432:5432 postgres:16-alpine`.
  - `test_both_stock_changes_count`: 20 simultaneous "+1 egg" requests on 1 egg give 21.
  - `test_cooking_during_an_add_loses_nothing`
  - `test_two_first_requests_make_one_kitchen`
  - `test_two_kitchens_add_the_same_new_ingredient`: both succeed and share one row.
  - `test_request_waiting_while_you_change_kitchens`: it does not write to the old kitchen.
  - The Task 3 migration test again on Postgres, and `test_every_table_has_row_level_security`.
- [ ] **Step 3:** Run both suites. Expected: FAIL, with the 20 adds losing some. Implement `locked_household`: read the profile, lock its household with `with_for_update()` and `populate_existing()`, re-read the profile, and start again if it moved. Use it on every route that writes. Insert new ingredients in a savepoint and re-read on conflict.
- [ ] **Step 4:** Run both suites, Postgres five times in a row. Expected: PASS each time. Commit: `Stop simultaneous changes from losing stock`.

### Task 5: Limit link reading

**Files:** Create `limits.py`; modify `routers/recipes.py`; test `tests/test_limits.py`, `test_recipes_router.py`

**Produces:** `spend(uses: list[tuple[str, int]], message: str) -> None`. It counts one use of each key over the last hour, or raises `429` and counts nothing if any key is full. It is thread-safe and forgets old keys.

- [ ] **Step 1:** Tests: use 21 is refused and allowed again after an hour; a refusal counts nothing; expired keys are removed. Router: 20 links per person, 5 for demo users, 200 overall; typed ingredient lines are never limited; the message is the one in spec §6.3.
- [ ] **Step 2:** Run. Expected: FAIL. Implement. The preview route depends on `current_user` only, so it holds no database connection while waiting for a page. Run. Expected: PASS. Commit: `Limit how often links are read`.

### Task 6: Invite, join and leave

**Files:** Modify `kitchens.py`; create `routers/households.py`; test `tests/test_kitchens.py`, `tests/postgres/test_concurrency.py`

**Consumes:** `spend`, `locked_household`, `me_out`. **Produces:** the rest of spec §6.1; `join(db, profile, code, bring_items: bool | None)`, `leave(db, profile)`, `delete_household(db, household_id)`.

- [ ] **Step 1:** Join tests, one for each row of both §5.2 tables. They include: 2 eggs plus 3 eggs is 5 with the older date, while eggs in another unit stay separate; both edited copies stay and the original stays hidden; your meal plan still opens your recipes; undoing a meal cooked before the move restores stock in the new kitchen.
- [ ] **Step 2:** Safety tests: `bring_items` left out with things present is `409` and changes nothing; an error raised halfway changes nothing; "don't bring" removes exactly your old kitchen's rows and no library recipe; a reset code is `404`; a demo kitchen's code is `404`; demo users get `403`; the 21st code lookup in an hour is `429`; codes work with spaces, hyphens and lower case.
- [ ] **Step 3:** Leave tests: new empty kitchen, shared things intact, your meals there unassigned, `409` when alone.
- [ ] **Step 4:** Postgres tests: two people joining each other both finish within 10 seconds and all their things still exist; someone joining your kitchen while you join another never loses anything.
- [ ] **Step 5:** Run. Expected: FAIL. Implement. Lock both kitchens in id order, then re-check the code and the members before changing anything. Run both suites. Expected: PASS. Commit: `Share a kitchen by invite`.

### Task 7: Demo kitchen

**Files:** Create `demo.py`; modify `auth.py`; test `tests/test_demo.py`

**Consumes:** `create_household`, `delete_household`. **Produces:** `create_demo(db, user) -> Profile`, called by `current_profile` when `is_anonymous` is true.

- [ ] **Step 1:** Tests: a demo visitor gets about 15 items and 4 planned meals; with the real library file, "Cook now" and this week's grocery list are not empty, and every `library_key` in the sample exists; two visitors do not see each other's changes; demo kitchens over 7 days old go with everything in them, while a real kitchen of the same age stays.
- [ ] **Step 2:** Run. Expected: FAIL. Implement, planning meals in the current UTC week. Run. Expected: PASS. Commit: `Add a demo kitchen that needs no sign-in`.

### Task 8: Sign-in in the browser

**Files:** Create `session.js`, `invite.js`, `pages/SignInPage.jsx`; modify `api.js`, `App.jsx`, `index.css`, `.env.example`, `package.json`; test `api.test.js`, `invite.test.js`

**Produces:** `session.js`: `getToken()`, `refresh()`, `signInWithGoogle()`, `startDemo()`, `signOut()`, `onSession(callback)`. `invite.js`: `parseCode(text) -> string | null`, `formatCode(code)`, `takeInviteFromUrl()`, `pendingInvite()`, `clearInvite()`. `api.js`: `getMe`, `updateMe`, `renameKitchen`, `resetInviteCode`, `getInvite`, `joinKitchen`, `leaveKitchen`; no function takes `householdId`.

- [ ] **Step 1:** Tests: every call sends the token; a `401` refreshes once and retries once, and a second `401` signs out; a `503` or network failure does not sign out; no URL or body contains `household_id`. `parseCode` accepts "abc-234", " ABC 234 " and a full invite link, and rejects 5 characters or `0`, `O`, `1`, `I`, `L`.
- [ ] **Step 2:** Run `npm test`. Expected: FAIL. Implement with `AuthClient` and `flowType: 'pkce'`. Never call the API from inside its auth-change callback, which can deadlock.
- [ ] **Step 3:** Build the gate and sign-in page from spec §11.1 and §11.2, including the invite text, the cancelled Google message, the early `/health` call and the 3-second "Waking the server" text. A failed `GET /me` shows **Try again**.
- [ ] **Step 4:** Run `npm test && npm run build`. Expected: PASS, at most 90 KB compressed. Commit: `Sign in with Google or try the demo`.

### Task 9: Profile menu, sharing and existing pages

**Files:** Create `components/ProfileMenu.jsx`, `components/JoinKitchen.jsx`; modify all four pages, `RecipeForm.jsx`, `RecipeSheet.jsx`, `recipeForm.js`, `planDefaults.js`; delete `me.js`; test `planDefaults.test.js`, `recipeForm.test.js`, `recents.test.js`

**Consumes:** Task 8's functions and `MeOut`. **Produces:** pages receive `me` as a prop; `defaultPlanEntry({ entries, weekStart, today, meId })` returns `assignedToId`; `recents.js` with `loadRecents(kitchenId)`, `saveRecents(kitchenId, items)`, `clearRecents()`.

- [ ] **Step 1:** Tests: plan defaults use ids; one kitchen's recent adds never show in another; signing out clears them. Run. Expected: FAIL. Implement. Expected: PASS.
- [ ] **Step 2:** Build the menu in spec §11.3 and the join confirmation in §5.2, with the second confirmation before deleting and the note about recipes when leaving. A `409` for a changed kitchen reloads `me` and asks again. The demo banner reads "Demo kitchen. Sign in to start your own."
- [ ] **Step 3:** The Meal Plan person control lists the kitchen's members and is hidden when there is one. The active page is keyed by kitchen id, so changing kitchens reloads everything.
- [ ] **Step 4:** `grep -rn "HOUSEHOLD_ID\|householdId\|household_id\|roommates" frontend/src` finds nothing. Run `npm test && npm run build`. Expected: PASS, at most 90 KB. Commit: `Share a kitchen from the profile menu`.

### Task 10: Check it for real, and document it

- [ ] **Step 1:** Copy `cheffy.db` to the scratch folder and upgrade the copy. Expected: 10 own recipes, 2 inventory items and 3,078 library recipes, all in place. Join its kitchen through the app with its code.
- [ ] **Step 2:** Walk the app at 390 px and 1280 px in headless Chrome, with an uncommitted stand-in for Supabase Auth on localhost: sign in, plan, shop, cook, undo, add and edit a recipe; a second person joins with and without bringing things, then leaves; the demo; sign out; the backend stopped.
- [ ] **Step 3:** Measure JavaScript size, memory and recipe response times against the limits. Run every suite.
- [ ] **Step 4:** Write the one-time copy script in the scratch folder, not the repo (spec §8.2). It previews by default, refuses to run twice, and is tested from a copy of `cheffy.db` into the test Postgres.
- [ ] **Step 5:** Update the README: local setup with `SUPABASE_URL`, the query showing an old kitchen's code, how to run the Postgres tests, dashboard steps, anonymous-user cleanup SQL, new measurements, and removal of the manual row level security steps. Commit: `Document accounts and kitchens`.
- [ ] **Step 6:** One fresh reviewer checks the whole branch against the spec. Fix real problems with a test for each, then report to Kam.

## What Kam does

- Before the real sign-in check: the Supabase, Google, Render and Vercel setup in spec §12.3.
- Upgrade the real `cheffy.db` after a backup, using the README steps.
- Say whether anything is already hosted. Existing Supabase tables need a backup and `alembic stamp 0001` before the first deploy.
- Decide when to push, open the PR and deploy.
