# Accounts, Kitchens and Onboarding: Design

**Status:** updated for the recipe library on 2026-12-25, waiting for Kam's approval. First proposed 2026-09-15. Follows the [weekly loop fixes](2026-12-25-weekly-loop-fixes-design.md) and the [recipe library](2026-12-25-recipe-library-design.md).

**What this update changed:** AI limits are gone with Gemini. The tables, joining rules and migration match the code as it is now. New: how existing data is kept, local sign-in, a limit on reading links, two leaks found in the current code, and a smaller sign-in package. §18 lists every call Kam should check.

**Later release:** §7, §9 and §10 (onboarding, preferences, allergy guard) are not part of this build. They are kept as written in September and still mention Gemini.

## 1. Why

Every page hardcodes `HOUSEHOLD_ID = 'roommates'`, the people are a literal list in `me.js`, and every endpoint trusts whatever `household_id` the browser sends. Hosted like this, anyone with the URL could read or change the kitchen.

Kam will be the only regular user for a few months, but wants an app worth showing on a resume. So it should work for strangers: sign in with Google, use it alone with no setup, or share a kitchen by inviting someone.

**Goals**
- A solo user goes from sign-in to a working app without meeting the idea of a household.
- Two people share one kitchen after one link and one confirmation.
- One kitchen can never read or change another's data, and tests prove it.
- Someone reviewing the app can try it without an account.

**Must not happen:** data silently lost on migrating, joining or leaving; the server used as an open web fetcher; a setup wizard before the app is usable.

**Limits:** free hosting, 200 MB server memory, 200 ms recipe responses. The compressed JavaScript limit rises from 60 KB to **90 KB** (§3.1).

## 2. Decisions

### 2.1 Approaches

| Approach | Trade-off |
|---|---|
| **A. Every person silently gets their own kitchen (chosen by Kam)** | One data model for solo and shared use. Joining has to deal with the kitchen you already have. |
| B. No household until someone creates one | Every query needs a "mine" and an "ours" path, and creating a household means moving data. |
| C. A create-or-join screen at sign-up | Simplest code, but a pointless question for a solo user. |

### 2.2 Agreed with Kam

| Question | Decision |
|---|---|
| Sign-in | Supabase Auth with **Google only** |
| Sharing | **Invite link plus short code**, resettable |
| Joining with things already added | The app asks whether to bring them |
| Leaving | You get a fresh solo kitchen; shared things stay behind |
| Kitchens per person | One |
| Recipe lists | One shared list per kitchen, next to the common library |
| Trying it out | **"Try the demo"** opens a private sample kitchen |
| Kam's real kitchen | Hosted, with the current recipes and inventory copied over once |

The code keeps `household`; everything a person sees says **kitchen**.

## 3. Architecture

### 3.1 Sign-in flow

```
Browser                         Supabase Auth                   Cheffy API
  |-- signInWithOAuth(google) ---->|  Google consent, redirect back
  |   or signInAnonymously() ----->|  (demo)
  |<------------- session (JWT) ---|
  |-- GET /me  Authorization: Bearer <JWT> ------------------------->|
  |                                |<-- JWKS (cached) --------------|  verify signature, exp, aud, iss
  |<--------------- profile + kitchen (both created on first call) --|
```

- The frontend uses `@supabase/auth-js`, the sign-in part of `supabase-js`, with the PKCE flow. Measured at version 2.121.0, it adds about 25 KB compressed; all of `supabase-js` adds about 61 KB, and Cheffy uses none of the rest. With today's 58 KB that makes about 83 KB before the new screens.
- `request()` in `api.js` attaches the access token to every call.
- **No request carries `household_id` anymore.** The API derives the kitchen from the verified user.

### 3.2 Token verification (backend)

Dependencies in `backend/app/auth.py`:

1. `current_user` verifies the bearer token with PyJWT's `PyJWKClient` against `<SUPABASE_URL>/auth/v1/.well-known/jwks.json`. It accepts `ES256` and `RS256` only and requires a valid `exp`, `aud == "authenticated"` and the project's `iss`. A bad token returns `401`. If the keys can't be fetched, it returns `503`, so a Supabase outage does not sign everyone out.
2. `current_profile` loads the caller's profile. If there is none, it creates the profile and its kitchen in one transaction. When two first requests arrive together, the loser of the primary-key conflict rolls back and re-reads.
3. `current_household` returns that profile's kitchen. It always exists, so no page needs a "no kitchen" state.
4. `locked_household` is the same but locks the row first (§3.4).

Every route except `/health` requires sign-in. A test walks the app's route list, so a new route cannot forget it.

### 3.3 Profiles live in our tables

Supabase keeps users in `auth.users`. Cheffy stores the same id in `profiles` without a foreign key, because local development runs on SQLite, which has no `auth` schema. `display_name` starts as Google's `full_name`, otherwise the part of the email before `@`, and can be edited. The email itself is not stored; the menu reads it from the browser's session.

### 3.4 Two changes at once

Cooking, undo, adding and editing stock all read a quantity and then write it, so on Postgres two simultaneous changes can lose one.

- Every request that changes a kitchen's data uses `locked_household`: `SELECT ... FOR UPDATE` on the `households` row before reading anything else. Changes within one kitchen run one after another; other kitchens are unaffected.
- After getting the lock it checks that the caller still belongs to that kitchen, since they may have moved while waiting, and starts again if not.
- Joining locks both kitchens, lowest id first, so two people joining each other cannot deadlock. It then re-checks who is in them.
- Ingredients are shared by all kitchens, so two kitchens adding the same new name can collide. The insert runs in a savepoint; on a conflict it reads the row the other request made.

SQLite ignores `FOR UPDATE`, so this is tested on real Postgres (§14).

## 4. Data model

Alembic migration `0003` (§8), on top of the existing `0001` and `0002`.

### 4.1 New tables

**`households`**

| Column | Type | Notes |
|---|---|---|
| `id` | int PK | |
| `name` | str, not null | starts as "&lt;display name&gt;'s kitchen", editable |
| `invite_code` | str(6), unique, not null | see §5 |
| `is_demo` | bool, not null | |
| `created_at` | datetime | |

**`profiles`**

| Column | Type | Notes |
|---|---|---|
| `id` | str(36) PK | the Supabase user id (`sub`); a string because SQLite has no UUID type |
| `display_name` | str, not null | |
| `household_id` | int FK households, not null, indexed | |
| `created_at` | datetime | |

### 4.2 Changed tables

| Table | Change |
|---|---|
| `inventory_items` | `household_id` changes from string to int FK, not null |
| `meal_plan_entries` | `household_id` changes to int FK, not null; `assigned_to` (a name) becomes `assigned_to_id`, FK `profiles.id`, nullable |
| `recipes` | `household_id` changes to int FK and **stays nullable** |
| `ingredients`, `recipe_ingredients` | unchanged; ingredient names stay shared |

The recipe rules stay as they are today:
- `household_id` null: a library recipe, visible to every kitchen, never edited or deleted.
- `household_id` set: that kitchen's own recipe. `copied_from_id` marks an edited copy, which hides the original for that kitchen only.
- `copied_from_id` only ever points at a library recipe, so moving recipes never leaves a link between two kitchens.

## 5. Kitchens and invites

### 5.1 Inviting

- The profile menu's **Invite someone** shows a link, `https://<app>/?join=ABC234`, and the code `ABC-234`, each with a copy button.
- Codes are 6 characters from `ABCDEFGHJKMNPQRSTUVWXYZ23456789` (no `0/O`, `1/I/L`), generated with `secrets` and unique. Typed input ignores case, spaces and hyphens.
- Any member can **reset** the code, which stops old links immediately. Codes do not expire on their own.
- The page saves the code from the link in `sessionStorage` and removes it from the address bar, so it survives the trip to Google.
- Looking up or joining with a code is limited to 20 tries an hour per person, so codes cannot be guessed.

### 5.2 Joining

The confirmation names the kitchen and its members, then depends on what you have now:

| Your current kitchen | What the app asks | Result |
|---|---|---|
| Just you, empty | "Join Kam's kitchen?" | Joined; the empty kitchen is deleted. |
| Just you, with things in it | "Bring your inventory, recipes and meal plan?" | **Bring:** see below. **Don't bring:** a second confirmation says they will be deleted. |
| Shared with others | "You'll leave Flat 3. Its things stay there." | Joined; the old kitchen is untouched except that your meals there become unassigned. |
| The same kitchen | Nothing | "You're already in this kitchen." |

"Empty" means no inventory, no recipes of its own and no meal plan entries.

**When you bring your things**

| Thing | What happens |
|---|---|
| Inventory | Moves over. Rows with the same ingredient and unit add together and keep the older date. |
| Your own recipes | Move over and keep their ids, so your meal plan still points at them. |
| Edited copies of library recipes | Move over the same way. |
| Both kitchens edited the same library recipe | **Both versions stay** in "Your recipes", and the library original stays hidden. Nobody's edit is dropped; anyone can delete the one they don't want. |
| You edited a library recipe the other kitchen uses unedited | Your version replaces the original in their lists. Their planned meals still open the original. |
| Two different recipes with the same name | Both stay. |
| Meal plan | Moves over, still assigned to you. Cooked meals can still be undone. |

The whole move is one transaction, so a failure leaves you where you were. If someone joined your old kitchen in the meantime, the request returns `409` and the app asks again, because the kitchen is now shared.

### 5.3 Leaving

**Leave kitchen** appears only when someone else is in it. You get a new empty kitchen, and your meals in the old one become unassigned. Recipes you added stay behind, and the confirmation says so. All members are equal: there is no owner, and removing someone else is out of scope.

## 6. API changes

### 6.1 New endpoints

```
GET   /me                          -> 200 MeOut         creates profile and kitchen on first call
PATCH /me  {display_name}          -> 200 MeOut

PATCH /households  {name}          -> 200 MeOut
POST  /households/invite-code      -> 200 MeOut         new code, old one invalid
GET   /households/invites/{code}   -> 200 InvitePreview  404 unknown code
POST  /households/join {code, bring_items}
                                   -> 200 MeOut         404 unknown code   409 see below
POST  /households/leave            -> 200 MeOut         409 only member
```

```python
class MemberOut(BaseModel):
    id: str
    display_name: str

class KitchenOut(BaseModel):
    id: int
    name: str
    invite_code: str | None          # None for a demo kitchen
    members: list[MemberOut]
    has_items: bool                  # decides whether joining asks about bringing things

class MeOut(BaseModel):
    id: str
    display_name: str
    is_demo: bool
    kitchen: KitchenOut

class InvitePreview(BaseModel):
    kitchen_name: str
    member_names: list[str]
```

- `bring_items` is `true`, `false` or left out. Left out while a solo kitchen has things in it, joining returns `409` and changes nothing, so a stale page can never delete data nobody was asked about. `bring_items` sent for a kitchen that is now shared also returns `409`.
- Invites, code resets, joining and leaving return `403` for demo users.

### 6.2 Changes to existing endpoints

- Every `household_id` parameter, body field and response field is removed.
- **Row access is always scoped to the caller's kitchen.** An inventory, meal plan or recipe id from another kitchen returns `404`, not `403`, which would confirm it exists. This includes planning a meal with another kitchen's `recipe_id`. Library recipes stay readable by everyone.
- **`POST /grocery-list` is deleted.** It reads any recipe by id with no kitchen check, and the app does not call it. Its tests move to `GET /grocery-list`, which does the same work from the meal plan.
- **`GET /ingredients/search` counts library recipes only** when deciding which names are common, plus names in the caller's inventory and own recipes. Today it counts every kitchen's recipes, so names strangers typed could appear.
- Typo matching when adding an ingredient compares against that same set, so a stranger's misspelling cannot capture your ingredient. An exact name still reuses the shared row.
- `assigned_to` becomes `assigned_to_id`; a non-member returns `422`. Responses also include `assigned_to_name`.

### 6.3 Limit on reading links

`POST /recipes/preview` makes the server fetch a page, so it needs a limit as well as sign-in.

- With a `url`: **20 an hour per person, 5 for demo users, 200 an hour overall.** Over the limit returns `429` with "Too many links for now. Try again in an hour, or type the recipe in."
- Previewing typed ingredient lines fetches nothing and has no limit.
- Counts are kept in memory by a small helper that §5.1 also uses. Render runs one process, and losing the counts on a restart is harmless, so no table is needed.
- This route does not hold a database connection while it waits for the page.

### 6.4 Demo

- **Try the demo** calls `signInAnonymously()`. The token's `is_anonymous` claim makes the API create a demo kitchen from a fixed sample: about 15 inventory items and a partly planned week of library recipes, chosen so "Cook now" and the grocery list both have something in them.
- The sample names recipes by `library_key`. A test checks that every one is still in the shipped library file.
- Each visitor gets a separate kitchen, so nobody sees another visitor's edits.
- A slim banner says "Demo kitchen. Sign in to start your own." Signing in starts fresh; demo changes are not carried over.
- Creating a demo kitchen also deletes demo kitchens older than 7 days, with everything in them, so no scheduled job is needed. Supabase does not remove old anonymous users itself; the README gets the cleanup SQL.

## 7. Onboarding and preferences

> **Later release.** Not part of this build. Kept from the 2026-09-15 design; it needs a fresh pass against §4 to §6 before it is planned. Until it ships, Cheffy knows nothing about allergies and must not imply that it does. When built, the questions are offered from a dismissible card rather than blocking the app.

### 7.1 The questions

One per screen, tap chips, **Back** and **Skip** on each, progress dots. Step 0 is required; everything else is skippable.

| # | Screen | Input | Stored as |
|---|---|---|---|
| 0 | What should we call you? | text, prefilled from Google | `display_name` |
| 1 | Any food allergies? | multi: peanuts, tree nuts, dairy, eggs, gluten, shellfish, fish, soy, sesame · **None** · other | `allergies`, `allergies_other` |
| 2 | Do you follow a diet? | multi: vegetarian, vegan, pescatarian, halal, kosher, no pork, no beef · **None** | `diets` |
| 3 | Anything you won't eat? | multi: mushrooms, olives, coriander, seafood, offal, very spicy · **Nothing** · other | `dislikes`, `dislikes_other` |
| 4 | Cuisines you love | multi grid: Italian, Mexican, Chinese, Indian, Thai, Japanese, Korean, Middle Eastern, Mediterranean, American, Caribbean, West African | `cuisines` |
| 5 | How spicy? | mild · medium · hot | `spice` |
| 6 | What's in your kitchen? | multi: oven, hob, microwave, air fryer, rice cooker, slow cooker | `equipment` |
| 7 | On prep day, how long can you cook? | under 30 min · about an hour · happy to spend the afternoon | `effort` |
| 8 | Food budget | tight · moderate · flexible | `budget` |
| 9 | How long should a batch last? | 2 · 3 · 4 days | `batch_days` |

Step 0 is shown **before kitchen setup** (§11.1), because the kitchen's default name and its member list both use it. Steps 1–9 come after.

On questions with a **None** option, choosing it stores `[]`; **Skip** stores `null` everywhere. On a phone the order matters: safety first, then taste, then logistics — if someone quits halfway, the questions that protect them are already answered.

### 7.2 Editing later

The profile menu's **Preferences** page renders the same questions as one scrolling form rather than a wizard, with a single Save. It uses the same components, so the two can't drift apart.

## 8. Migration and existing data

### 8.1 Migration `0003`

1. Create `households` and `profiles`.
2. Create one kitchen, named "Our kitchen" with a random invite code, for each distinct `household_id` string in `inventory_items`, `meal_plan_entries` and `recipes`. An empty database gets none.
3. Replace the string columns with integer foreign keys to those kitchens. Library recipes keep null.
4. Replace `assigned_to` with `assigned_to_id`. Names cannot be matched to accounts that do not exist yet, so existing assignments become unassigned. `cheffy.db` has no meal plan entries, so nothing is lost there.
5. On Postgres, enable row level security on every table, including `alembic_version`. The browser now holds a Supabase key, so this must not depend on a manual step. The API connects as the tables' owner, so it is not affected. A Postgres test fails if any table lacks it.

There is no downgrade: the way back is the backup taken before upgrading. Startup on Render already runs `alembic upgrade head`, so `render.yaml` does not change.

### 8.2 How Kam gets the existing kitchen

- **Local:** back up `cheffy.db`, then upgrade. The old kitchen has no members but does have an invite code. Kam signs in, opens **Join with a code** and enters it. This is the normal joining path, so it needs no extra code. The README gives the one-line query that shows the code.
- **Hosted:** Kam signs in once, then runs a one-time script that copies the 10 recipes and 2 inventory items from `cheffy.db` into the kitchen with a given invite code. It matches ingredients by name, refuses to run twice, and prints what it would do unless told to write. It is not committed. Kam runs it, because it needs the database password.
- **If Supabase already has tables,** look at their contents and back them up first. A database from before Alembic needs `alembic stamp 0001` once.

## 9. Personalised prompts

> **Later release.** Not part of this build. Kept from the 2026-09-15 design; it needs a fresh pass against §4 to §6 before it is planned. Until it ships, Cheffy knows nothing about allergies and must not imply that it does.

### 9.1 Merging a kitchen's preferences

`backend/app/kitchen_profile.py` builds a `KitchenProfile` for a scope:

| Preference | *For you* | *Kitchen* | Why |
|---|---|---|---|
| Allergies | **union of all members** | **union of all members** | Shared fridge, pans and boards; a personal recipe can be planned for someone else. |
| Diets | **yours** | **union of all members** | A diet is a choice; an allergy is not. A vegetarian's roommate can still get meat on their own list. |
| Dislikes | yours | union, as *"try to avoid"* | Soft — a hard union would over-constrain. |
| Cuisines | yours | union | |
| Spice | yours | **mildest** answered | Everyone has to be able to eat it. |
| Equipment | union | union | Everyone is describing the same kitchen. |
| Effort, budget | yours | **lowest** answered | The dish has to work for whoever cooks it. |
| Batch days | yours | longest answered | |
| People eating | 1 | member count | |

Unanswered (`null`) fields are left out of the merge entirely.

### 9.2 Into the prompt

`gemini_client.py`'s hardcoded *"two university housemates"* paragraph is replaced by one rendered from the `KitchenProfile`, in two parts:

- **Must** — allergies and diets, phrased as absolute constraints.
- **Prefer** — everything else.

A kitchen where nobody has onboarded gets today's default wording, so suggestions still work before anyone answers a question. The quality bar and the ladder (cook tonight → a different direction → worth a small shop) from the prompt rewrite are kept.

## 10. Allergy guard

> **Later release.** Not part of this build. Kept from the 2026-09-15 design; it needs a fresh pass against §4 to §6 before it is planned. Until it ships, Cheffy knows nothing about allergies and must not imply that it does.

The prompt is not a guarantee, so `backend/app/allergens.py` checks every recipe **before a person sees it**.

- A table maps each allergy key to ingredient keywords, matched on word boundaries against normalized ingredient names. A few entries that are easy to miss:
  - `gluten` → wheat, flour, bread, pasta, couscous, barley, rye, seitan, breadcrumb, **soy sauce**
  - `dairy` → milk, butter, cheese, cream, yogurt, ghee, whey, paneer
  - `peanuts` → peanut, groundnut, satay
  - `soy` → soy, tofu, tempeh, edamame, miso, **soy sauce**
  - `fish` → salmon, tuna, cod, anchovy, sardine, **fish sauce**
- Word boundaries keep `butternut squash` from matching `butter`.
- Free-text `allergies_other` is split into words and matched the same way — best effort.
- **Where it runs:**
  - on Gemini's suggestions and search candidates, before they are saved or returned — matches are dropped;
  - on `GET /recipes`, so if someone with an allergy joins later, existing kitchen recipes that conflict are **hidden, not deleted**.
- If the guard removes some suggestions, the response simply has fewer. It does not re-query Gemini.
- When the kitchen has any allergy recorded, the recipe sheet shows *"Checked against your kitchen's allergies — always read the ingredients."* The guard is a safety net, not a certification, and the UI should not claim otherwise.

## 11. Frontend

### 11.1 App gate

`App.jsx` resolves, in order:

1. **Session loading:** a skeleton, never a flash of the sign-in page.
2. **No session:** the sign-in page.
3. **A pending invite code:** the join confirmation (§5.2), on top of the app. Cancelling discards the code. In a demo session it asks the person to sign in with Google first.
4. Otherwise, the tabs.

A `401` refreshes the session once and retries; if that fails, it signs out and returns to step 2. Any other failure of `GET /me` shows an error with **Try again**, not the sign-in page.

### 11.2 Sign-in page

```
            Cheffy
  Plan meals around what's already
        in your kitchen.

     [ Continue with Google ]
     [     Try the demo     ]
```

- Arriving through an invite link adds "Sign in to join the kitchen you were invited to" and hides the demo button.
- The page calls `/health` when it opens, so a sleeping free server starts waking while the person reads. If the first real call takes over 3 seconds, the skeleton says "Waking the server, this can take a minute."

### 11.3 Profile menu

The `I'm Kam` chip becomes the person's initial and opens:

```
Kam                      [edit]
kam@example.com
-------------------------------
Kam's kitchen            [edit]
Kam, Sam
[ Invite someone ]
[ Join with a code ]
[ Leave kitchen ]       only when shared
-------------------------------
[ Sign out ]
```

A solo user sees no members line. Demo users see only their name and **Sign in**.

### 11.4 Existing pages

- The Meal Plan person control offers the kitchen's real members and is hidden when there is one. New meals are assigned to the person adding them, as today.
- `HOUSEHOLD_ID`, the `householdId` parameters and `me.js` are removed. `planDefaults.js` takes the current person's id.
- The Inventory page's recent adds are saved per kitchen id. Signing out clears them.
- Changing kitchens reloads every tab's data.

## 12. Configuration and setup

### 12.1 Environment

| Where | Variable | Notes |
|---|---|---|
| Backend | `SUPABASE_URL` | issuer and JWKS URL are derived from it; the API refuses to start without it |
| Frontend | `VITE_SUPABASE_URL` | |
| Frontend | `VITE_SUPABASE_PUBLISHABLE_KEY` | safe in the browser by design |

New dependencies: backend `PyJWT[crypto]`; frontend `@supabase/auth-js`.

### 12.2 Local development

- Local development signs in with Google through the real Supabase project, while the data stays in local SQLite. There is no "skip sign-in" setting, because one switched on by mistake in production would open every kitchen.
- Backend tests sign tokens with their own ES256 key and never touch the network.
- Browser checks during the build use a small stand-in for Supabase Auth on localhost, reached by pointing `SUPABASE_URL` at it. It is not committed. So building does not have to wait for the dashboard setup, but the real Google sign-in is only proven after it.

### 12.3 One-time dashboard setup (done by Kam)

**Supabase**
- Confirm the project uses asymmetric JWT signing keys. With the legacy shared secret every request would fail.
- Enable the **Google** provider and **anonymous sign-ins**.
- Set the Site URL to the Vercel URL, and allow it, `http://localhost:5173` and `http://localhost:5180` as redirects.
- Turn off the Data API, as the README already describes.

**Google Cloud**
- Create an OAuth client (web application) with redirect URI `https://<ref>.supabase.co/auth/v1/callback`.
- Publish the consent screen; in testing mode only listed testers can sign in.

**Render and Vercel**
- Add the variables in §12.1.

## 13. Error handling

| Situation | API | What the person sees |
|---|---|---|
| Missing, expired or forged token | `401` | Back to sign-in |
| Supabase keys unreachable | `503` | "Can't check your sign-in right now. Try again." |
| Google sign-in cancelled | none | Sign-in page, "Sign-in didn't finish. Try again." |
| Wrong or reset invite code | `404` | "This invite no longer works. Ask for a new link." |
| Joining your own kitchen | `409` | "You're already in this kitchen." |
| Your kitchen changed while joining | `409` | The confirmation again, with the current choices |
| Too many links or codes | `429` | The message in §6.3, or "Too many tries. Wait an hour." |
| Row from another kitchen | `404` | The page's normal error state |
| Assigning a meal to a non-member | `422` | Not reachable from the UI |

## 14. Testing

**Backend**
- Auth: a valid token works; expired, wrong audience, wrong issuer, bad signature, HS256 and missing tokens return `401`; unreachable keys return `503`. Every route except `/health` refuses a request without a token.
- **Isolation:** for every route that takes an id, a member of kitchen A gets `404` for kitchen B's row and B's data is unchanged. Lists, search, home and groceries never include B's data. Ingredient search and typo matching never use names only another kitchen has.
- Joining: every row of both §5.2 tables, a reset code failing, a missing `bring_items` changing nothing, and a mid-join failure changing nothing.
- Leaving: a fresh kitchen, shared data intact, meals unassigned, `409` when alone.
- Demo: seeded and isolated, `403` on invites and joining, old demo kitchens removed and real ones never.
- Limits: per person, demo and overall, and typed lines not counted.
- Migration: `alembic upgrade head` then `alembic check`; a `0002` database with library recipes, own recipes, an edited copy, stock and a plan keeps all of it. Also rehearsed on a copy of `cheffy.db`.

**On real Postgres** (Docker, run when `TEST_DATABASE_URL` is set, skipped otherwise)
- The migration from empty and from a filled `0002` database, and row level security on every table.
- Two simultaneous stock changes both count, and cooking during an edit loses nothing.
- Two first requests create one profile and one kitchen.
- Two people joining each other finish without a deadlock, and nobody's things are lost.
- Two kitchens adding the same new ingredient both succeed.

**Frontend**
- Vitest for invite-code parsing, `planDefaults` with ids, per-kitchen storage keys, and the token and `401` handling in `api.js`.
- In a browser at 390 px and 1280 px: sign in, invite and join from a second account with and without bringing things, leave, demo, sign out, and one run with the backend stopped.
- The size, memory and response limits in §1, measured again.

## 15. Out of scope

- Email codes, phone sign-in, passwords, email invitations
- Several kitchens per person; removing another member; an owner role
- Turning a demo kitchen into a real account
- Account deletion and data export
- Personal recipe lists, onboarding, preferences and the allergy guard (later release)

## 16. Before hosting

All of these must be true before real data goes online:

- The isolation and Postgres tests in §14 pass.
- Row level security is on for every table.
- Any existing hosted database is backed up and stamped (§8.2).
- Kam has finished the dashboard setup and signed in with Google on the hosted app.

## 17. Risks

- **It touches every router and page.** Build the foundation (schema, auth, kitchens) first; routers and pages follow one at a time. The [2026-09-16 plan](../plans/2026-09-16-accounts-kitchens.md) is outdated and will be replaced.
- **The free API sleeps.** A reviewer may wait about a minute on the first visit. Waking it from the sign-in page softens this; an always-on instance costs money, so that is left for Kam to decide at launch.
- **Supabase pauses idle free projects** after 7 days, which would take the demo down. Regular use prevents it.
- **Someone could script demo sign-ins.** Supabase limits anonymous sign-ins per IP address, old demo kitchens are deleted, and link reading has an overall cap. Using up that cap would block link reading for everyone for up to an hour; typing recipes in keeps working.

## 18. Calls made while writing, for Kam to check

1. If both kitchens edited the same library recipe, both versions stay (§5.2).
2. Bringing your things also brings the meal plan. Not bringing them deletes them, after a second confirmation.
3. Recipes you added stay behind when you leave a shared kitchen.
4. Any member can reset the invite code or rename the kitchen; there is no owner.
5. The JavaScript limit rises from 60 KB to 90 KB.
6. Link limits are 20 an hour per person, 5 for the demo and 200 overall.
7. The unused `POST /grocery-list` is deleted.
8. Local development uses real Google sign-in, with no way to switch it off.
9. The email address is not stored in Cheffy's tables.
10. Demo edits are thrown away when someone signs in.
