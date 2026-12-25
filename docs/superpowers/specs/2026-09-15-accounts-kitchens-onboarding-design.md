# Accounts, Kitchens and Onboarding — Design

**Status:** revised and approved 2026-12-25. On hold until the recipe library is designed: that work removes Gemini, so §6.3 (AI limits) and the recipe tables in §4 need another look first. First proposed 2026-09-15. Builds on the MVP in [2026-09-11-mvp-plan.md](../plans/2026-09-11-mvp-plan.md) and follows the [weekly loop fixes](2026-12-25-weekly-loop-fixes-design.md).

**What the revision changed:** everyone gets a kitchen automatically instead of choosing "create or join"; sign-in is Google only; invites are links; people can leave a kitchen; there is a no-login demo and a daily AI limit. Personal recipe lists, onboarding questions, preferences and the allergy guard (§7, §9, §10) move to a later release.

## 1. Why

Cheffy has no users. Every page hardcodes `HOUSEHOLD_ID = 'roommates'`, the people are a literal `MEMBERS` list in `me.js`, and every endpoint trusts whatever `household_id` the browser sends. Hosted like this, anyone with the URL could read or change the kitchen and spend the Gemini quota.

Kam will be the only regular user for a few months, but wants an app worth showing on a resume. So it should work for strangers: sign in with Google, use it alone with no setup, or share a household by inviting someone.

**Goals**
- A solo user goes from sign-in to a working app without meeting the idea of a household.
- Two people share one kitchen after one link and one tap.
- One kitchen can never read or change another's data, and tests prove it.
- Someone reviewing the app can try it without an account.

**Must not happen:** data silently lost on joining or leaving, a stranger running up the Gemini bill, or a setup wizard before the app is usable.

## 2. Decisions

### 2.1 Approaches considered

| Approach | Trade-off |
|---|---|
| **A. Every person silently gets their own kitchen (chosen by Kam)** | One data model for solo and shared use. Joining has to deal with the kitchen you already have. |
| B. No household until someone creates one | Every query needs a "mine" and an "ours" path, and creating a household means moving data. |
| C. A create-or-join screen at sign-up (the 2026-09-15 version) | Simplest code, but a pointless question for a solo user. |

### 2.2 Agreed with Kam

| Question | Decision |
|---|---|
| Sign-in | Supabase Auth with **Google only**. Email codes can come later; they need a separate email provider. |
| Sharing | **Invite link plus short code**, resettable. |
| Joining with things already added | The app asks whether to bring them. |
| Leaving | You get a fresh solo kitchen; shared things stay behind. |
| Kitchens per person | One. |
| Recipe lists | One shared list per kitchen for now. |
| Trying it out | **"Try the demo"** opens a private sample kitchen. |
| AI cost | Daily limit per kitchen plus an overall cap. |

Naming: the code keeps `household`; everything a person sees says **kitchen**.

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

- The frontend uses `@supabase/supabase-js` for sign-in and token refresh.
- `request()` in `api.js` attaches `Authorization: Bearer <access token>` to every call.
- **No request carries `household_id` anymore.** The API derives the kitchen from the verified user.

### 3.2 Token verification (backend)

Dependencies in `backend/app/auth.py`:

1. `current_user` reads the bearer token and verifies it with PyJWT's `PyJWKClient` against `https://<ref>.supabase.co/auth/v1/.well-known/jwks.json`, accepting `ES256` and `RS256` only. HS256 is rejected, because accepting it would mean holding a signing secret in the API. It requires a valid `exp`, `aud == "authenticated"` and the project's `iss`. Any failure returns `401`.
2. `current_profile` loads the caller's profile. If there is none, it creates the profile and its kitchen in one transaction. Two simultaneous first requests must end with one of each: the loser of the primary-key conflict rolls back and re-reads.
3. `current_household` returns that profile's kitchen. It always exists, so no page needs a "no kitchen" state.

The Supabase project must be using asymmetric signing keys; with the legacy shared secret the JWKS endpoint returns no keys and every request would fail. Check this in the dashboard first (§12.2).

### 3.3 Why profiles live in our tables

Supabase keeps users in its own `auth.users` table. Cheffy does not foreign-key into it: local development runs on SQLite, which has no `auth` schema, and tests would need a live Supabase. The `profiles` row is keyed by the same UUID. `display_name` starts as Google's `full_name`, otherwise the part of the email before `@`, and can be edited from the profile menu.

## 4. Data model

All of this lands as Alembic migration `0001` (§8).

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
| `email` | str, nullable | demo users have none |
| `display_name` | str, not null | |
| `household_id` | FK households, **not null** | |
| `created_at` | datetime | |

**`ai_usage`**

| Column | Type | Notes |
|---|---|---|
| `scope` | str | `kitchen:<id>` or `global`; primary key with `day` |
| `day` | date | UTC |
| `count` | int, not null | |

### 4.2 Changed tables

| Table | Change |
|---|---|
| `inventory_items` | `household_id` becomes int FK `households.id` |
| `meal_plan_entries` | `household_id` becomes int FK; `assigned_to` (a name) becomes `assigned_to_id`, FK `profiles.id`, nullable; keeps the cooked columns from the loop fixes |
| `recipes` | gains `household_id` int FK, not null |
| `ingredients`, `recipe_ingredients` | unchanged; ingredient names stay global |

The `preferences` table and a personal-recipe `owner_id` are not created until the release that uses them.

## 5. Kitchens and invites

### 5.1 Inviting

- The profile menu's **Invite someone** shows a link, `https://<app>/?join=ABC234`, and the code `ABC-234`, each with a copy button.
- Codes are 6 characters from `ABCDEFGHJKMNPQRSTUVWXYZ23456789` (no `0/O`, `1/I/L`), generated with `secrets` and unique. Typed input ignores case, spaces and hyphens.
- Any member can **reset** the code, which stops old links immediately. Codes do not expire on their own.
- The page saves the code from the link in `sessionStorage` and removes it from the address bar, so it survives the trip to Google.

### 5.2 Joining

The confirmation names the kitchen and its members, then depends on what you have now:

| Your current kitchen | What the app asks | Result |
|---|---|---|
| Just you, empty | "Join Kam's kitchen?" | Joined; the empty kitchen is deleted. |
| Just you, with things in it | "Bring your inventory, recipes and meal plan?" | **Bring:** all three move over, and matching inventory rows add together. **Don't bring:** a second confirmation says they will be deleted. |
| Shared with others | "You'll leave Flat 3. Its things stay there." | Joined; the old kitchen is untouched except that your meals there become unassigned. |
| The same kitchen | Nothing | "You're already in this kitchen." |

The whole move is one transaction, so a failure leaves you where you were.

### 5.3 Leaving

**Leave kitchen** appears only when someone else is in it. You get a new empty kitchen, and your assigned meals in the old one become unassigned. All members are equal: there is no owner, and removing someone else is out of scope.

## 6. API changes

### 6.1 New endpoints

```
GET   /me                          -> 200 MeOut         creates profile and kitchen on first call
PATCH /me  {display_name}          -> 200 MeOut

PATCH /households  {name}          -> 200 MeOut
POST  /households/invite-code      -> 200 MeOut         new code, old one invalid
GET   /households/invites/{code}   -> 200 InvitePreview  404 unknown code
POST  /households/join {code, bring_items}
                                   -> 200 MeOut         404 unknown code   409 already in it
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
    email: str | None
    display_name: str
    is_demo: bool
    kitchen: KitchenOut

class InvitePreview(BaseModel):
    kitchen_name: str
    member_names: list[str]
```

The join and leave endpoints, invites and code resets return `403` for demo users.

### 6.2 Changes to existing endpoints

- Every `household_id` parameter and body field is removed.
- **Row access is always scoped to the caller's kitchen.** Any inventory, meal plan or recipe id from another kitchen returns `404`, not `403`, which would confirm it exists. This includes planning a meal with another kitchen's `recipe_id`.
- `GET /recipes` and the duplicate-name check in `/recipes/suggest` look only at the caller's kitchen.
- `GET /ingredients/search` returns only ingredients used in the caller's inventory or recipes. The table is global, so searching all of it would show people what strangers typed.
- `assigned_to` becomes `assigned_to_id`; a non-member returns `422`. Responses also include `assigned_to_name`.

### 6.3 AI limits

- `/recipes/search` and `/recipes/suggest` each use one unit from the kitchen's daily allowance and one from the global one.
- Defaults, overridable by environment variable: **20 per kitchen, 5 per demo kitchen, 200 overall**, reset at midnight UTC.
- A unit is reserved with a conditional update before calling Gemini, so parallel requests cannot pass the limit. It is returned if the call fails.
- Over the limit returns `429` with "That's all the recipe ideas for today. More tomorrow." An automatic suggestion that hits the limit fails quietly; saved recipes keep working.

### 6.4 Demo

- **Try the demo** calls `signInAnonymously()`. The token's `is_anonymous` claim makes the API create a demo kitchen filled from a fixed sample: inventory, about eight recipes and a partly planned week. No Gemini call is needed.
- Each visitor gets a separate kitchen, so nobody sees another visitor's edits.
- A slim banner says "Demo kitchen. Sign in to start your own." Signing in starts fresh; demo changes are not carried over.
- Creating a demo kitchen also deletes demo kitchens older than 7 days, so no scheduled job is needed. Supabase does not remove old anonymous users itself; the README gets the cleanup SQL.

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

## 8. Migrations

- Add **Alembic**, with `render_as_batch=True` so SQLite can apply column changes locally.
- Migration `0001` creates the §4 schema from scratch, including the cooked columns. Local databases are recreated. If Supabase already has tables, look at their contents and ask before dropping them.
- On Postgres the migration also enables row level security on every table, including `alembic_version`. The browser now holds a Supabase key, so this must not depend on remembering a manual step.
- `Base.metadata.create_all` is removed from the app's startup. Tests keep using it on their in-memory database.
- A test runs `alembic upgrade head` on a fresh SQLite file and then `alembic check`, so a forgotten migration fails the suite.
- On Render, `startCommand` becomes `alembic upgrade head && uvicorn app.main:app --host 0.0.0.0 --port $PORT`.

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
3. **A pending invite code:** the join confirmation (§5.2), on top of the app. Cancelling discards the code.
4. Otherwise, the tabs.

A `401` from any call signs out and returns to step 2.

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

- The Meal Plan person chip cycles through the kitchen's real members and is hidden when there is one.
- `HOUSEHOLD_ID`, the `householdId` parameters and `me.js` are removed. `planDefaults.js` takes the current person's id.
- Saved browser state (recent adds, search candidates, last-suggested inventory) is keyed by kitchen id and cleared on sign-out.

## 12. Configuration and setup

### 12.1 Environment

| Where | Variable | Notes |
|---|---|---|
| Backend | `SUPABASE_URL` | issuer and JWKS URL are derived from it |
| Backend | `AI_LIMIT_KITCHEN`, `AI_LIMIT_DEMO`, `AI_LIMIT_GLOBAL` | optional, defaults in §6.3 |
| Frontend | `VITE_SUPABASE_URL` | |
| Frontend | `VITE_SUPABASE_PUBLISHABLE_KEY` | safe in the browser by design |

New dependencies: backend `alembic`, `PyJWT[crypto]`; frontend `@supabase/supabase-js`.

Local development signs in against the real Supabase project while data stays in local SQLite. Tests never touch the network: they sign tokens with their own ES256 key pair.

### 12.2 One-time dashboard setup (done by Kam)

**Supabase**
- Confirm the project uses asymmetric JWT signing keys.
- Enable the **Google** provider and **anonymous sign-ins**.
- Set the Site URL to the Vercel URL, and allow it and `http://localhost:5173` as redirects.
- Turn off the Data API, as the README already describes.

**Google Cloud**
- Create an OAuth client (web application) with redirect URI `https://<ref>.supabase.co/auth/v1/callback`.
- Publish the consent screen; in testing mode only listed testers can sign in.

## 13. Error handling

| Situation | API | What the person sees |
|---|---|---|
| Missing, expired or forged token | `401` | Back to sign-in |
| Google sign-in cancelled | none | Sign-in page, "Sign-in didn't finish. Try again." |
| Wrong or reset invite code | `404` | "This invite no longer works. Ask for a new link." |
| Joining your own kitchen | `409` | "You're already in this kitchen." |
| Row from another kitchen | `404` | The page's normal error state |
| Assigning a meal to a non-member | `422` | Not reachable from the UI |
| AI limit reached | `429` | The message in §6.3 |

## 14. Testing

**Backend**
- Auth: a valid token works; expired, wrong audience, wrong issuer, bad signature, HS256 and missing tokens all return `401`.
- First sign-in: creates one profile and one kitchen, also when two requests arrive together.
- **Isolation:** for every route that takes an id, a member of kitchen A gets `404` for kitchen B's row. Ingredient search never returns names used only by another kitchen.
- Joining: every row of the §5.2 table, matching inventory adding together, a reset code failing, and a mid-join failure changing nothing.
- Leaving: a fresh kitchen, shared data intact, meals unassigned, `409` when alone.
- Demo: seeded and isolated, `403` on invites and joining, old demo kitchens removed and real ones never.
- AI limits: per kitchen, demo and global; a failed call returns its unit.
- Migrations: `alembic upgrade head`, then `alembic check`.

**Frontend**
- Vitest for invite-code parsing, `planDefaults` with ids, and per-kitchen storage keys.
- By hand in a browser: Google sign-in, invite and join from a second account with and without bringing things, leave, demo, sign out, and one run with the backend stopped.

## 15. Out of scope

- Email codes, phone sign-in, passwords, email invitations
- Several kitchens per person; removing another member; an owner role
- Turning a demo kitchen into a real account
- Account deletion and data export
- Personal recipe lists, onboarding, preferences and the allergy guard (later release)

## 16. Risks

- **It touches every router and page.** Build the foundation (schema, auth, kitchens) first; routers and pages follow one at a time. The [2026-09-16 plan](../plans/2026-09-16-accounts-kitchens.md) must be rewritten to match this revision before anyone starts.
- **The free API sleeps.** A reviewer may wait about a minute on the first visit. Waking it from the sign-in page softens this; an always-on instance is the real fix and costs money, so it is left for Kam to decide at launch.
- **Supabase pauses idle free projects** after 7 days, which would take the demo down. Regular use prevents it.
- **Someone could script demo sign-ins.** Supabase limits anonymous sign-ins per IP address, and the global AI cap bounds the cost, though using it up would also block real kitchens until midnight UTC.

- **Two people changing stock at the same moment can lose one change on Postgres.** Cooking, undo, adding and editing all read a quantity and then write it. SQLite is not affected. **This must be fixed before hosting:** lock the caller's `households` row at the start of every request that changes inventory, and test it against a real Postgres.

## 17. Calls made while writing, for Kam to check

1. Bringing your things also brings the meal plan. We had only discussed inventory and recipes, but dropping the plan would lose data.
2. Choosing not to bring them deletes them, after a second confirmation.
3. Any member can reset the invite code or rename the kitchen; there is no owner.
4. The AI limits are 20, 5 and 200 a day.
5. Demo edits are thrown away when someone signs in.
