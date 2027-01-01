# Cheffy

Cook with what you have: tap or type the groceries in your kitchen, and a library of about 3,000 recipes is sorted by how much of each one you already have. Cook a recipe right away, or put what it is missing on the shopping list. Planning meals for the week is an extra.

Sign in with Google and you have a kitchen of your own. Share it by sending someone a link, or try the demo without signing in.

Backend: FastAPI + SQLAlchemy in `backend/`. Frontend: React + Vite in `frontend/`. Designs live in `docs/superpowers/specs/`.

## Run it locally

Signing in goes through a real [Supabase](https://supabase.com) project, also on your own machine; the data stays in a local SQLite file. Do the Supabase and Google steps under [Deploy](#deploy) first, then copy `backend/.env.example` to `backend/.env` and `frontend/.env.example` to `frontend/.env` and fill in the project's address and publishable key.

Backend (Python 3.12; `rapidfuzz` does not build on newer interpreters):

```bash
cd backend
python3.12 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
alembic upgrade head         # creates or updates cheffy.db
python -m app.library load   # fills in the recipe library
uvicorn app.main:app --reload --port 8000
```

Frontend:

```bash
cd frontend
npm install
npm run dev
```

Open http://localhost:5173. The frontend talks to http://localhost:8000 unless `VITE_API_URL` says otherwise. The `.env.example` files list the other settings.

If another app already uses those ports, pick others and tell each side about the other:

```bash
ALLOWED_ORIGINS=http://localhost:5180 uvicorn app.main:app --reload --port 8010   # in backend/
VITE_API_URL=http://localhost:8010 npm run dev -- --port 5180                     # in frontend/
```

Supabase only sends people back to addresses on its list, so add the web address there too.

Tests: `cd backend && python -m pytest` and `cd frontend && npm test`. They never use the network.

Some backend tests need a real Postgres, because SQLite has no row locks. They are skipped unless you point them at one. **They wipe the database**, so they refuse any that isn't called `cheffy_test`:

```bash
docker run --rm -d --name cheffy-test-pg -e POSTGRES_PASSWORD=test -e POSTGRES_DB=cheffy_test -p 55432:5432 postgres:16-alpine
TEST_DATABASE_URL=postgresql://postgres:test@localhost:55432/cheffy_test python -m pytest   # in backend/
```

## Accounts and kitchens

The code says "household"; everything people see says "kitchen".

- The API checks the Supabase token on every request and works out the kitchen from it. No request names a kitchen, and another kitchen's row is a 404. `tests/test_isolation.py` fails if a new route breaks either rule.
- Every request that changes a kitchen locks that kitchen's row first (`locked_household`), so two people changing the stock at once can't lose a change.
- Demo kitchens are private to each visitor and deleted after 7 days, when the next demo starts.
- Reading recipe links is limited to 20 an hour per person, 5 in a demo and 200 overall.

- Each kitchen chooses its basics, the things it always has. They never count as missing (`app/basics.py`).
- Each person says what they like and what to leave out (`app/tastes.py`). Suggestions start with well-known full meals that suit them. Leaving something out goes by ingredient names, so it is not safe for allergies.
- Each kitchen ticks off the seasonings it has (`SEASONINGS` in `app/ingredient_rules.py`). Until then it is assumed to have them all. Recipes show the ones it lacks and what to use instead, but they never lower the match.
- A grocery without an amount means "have it". The app never makes an amount up.

**A database from before accounts** keeps everything when upgraded, in a kitchen with nobody in it. Sign in, choose **Join with a code** in the menu, and enter its code:

```bash
sqlite3 cheffy.db "select name, invite_code from households where id not in (select household_id from profiles)"
```

For a hosted database, run the same `select` in Supabase's SQL editor.

## The recipe library

`backend/app/library/library.json.gz` holds 3,078 recipes from the [Wikibooks Cookbook](https://en.wikibooks.org/wiki/Cookbook:Table_of_Contents) (CC BY-SA 4.0) and [Public Domain Recipes](https://publicdomainrecipes.com) (Unlicense), with nutrition worked out from USDA FoodData Central. [LICENCE.md](backend/app/library/LICENCE.md) has the details. The file is built offline by [`tools/library/`](tools/library/README.md), so none of that code or data runs on the server.

You can add your own recipes by hand or from a link. Links work on sites that publish schema.org recipe data; the server only opens public addresses.

Nutrition is only shown when a recipe states its servings and nearly all of its ingredients have a known weight. That is about 250 recipes, so the nutrition filters return few results.

Measured on an Apple laptop with 40 items in the kitchen:

| | Measured | Limit |
|---|---|---|
| Recipes tab, API response | 11 ms (200 ms the first time after a start) | 200 ms |
| Search, API response | 7 ms | 200 ms |
| Server memory with the library loaded | 115 MB | 200 MB |
| Library file | 1.2 MB | 3 MB |
| Frontend JavaScript, compressed | 89 KB | 90 KB |

## Things that bite

- **Run `alembic upgrade head` after pulling a schema change.** A stale file shows up as `OperationalError` about a missing column. Schema changes are migrations in `backend/alembic/versions/`.
- **A database from before migrations needs `alembic stamp 0001` once, before the first upgrade.** Otherwise the upgrade tries to create tables that already exist. Back it up first. This applies to a hosted database too.
- **Restart the server after loading a new library.** It keeps the recipes in memory.
- **`uvicorn --reload` has been unreliable here.** If a backend change does not seem to take effect, stop the server fully and start it again before debugging anything else.
- **A migration that adds a table** must also enable row level security on it, as `0003` and `0005` do. The Postgres tests check.

## Deploy

One shared database, one API, one frontend URL: Supabase project `cheffy` (us-east-2), Render service `cheffy-api` (Ohio, free plan), and a Vercel project that still has to be created on Kam's account (the first one was on a former collaborator's).

1. **Supabase**: create the project in us-east-2 so it sits next to the API. Open **Connect → Session pooler** and copy that string, host included (user `postgres.<project-ref>`, port 5432; the host cannot be worked out from the region). Not the direct `db.<ref>.supabase.co` string: it is IPv6-only and Render is IPv4-only.
   In the same project:
   - **Authentication → Signing keys**: it must use asymmetric keys (ES256 or RS256). With the legacy shared secret, every request fails.
   - **Authentication → Sign In / Providers**: turn on **Google** and **anonymous sign-ins** (for the demo).
   - **Authentication → URL Configuration**: set the Site URL to the Vercel production URL. Add that, `http://localhost:5173` and `http://localhost:5180` as redirect URLs.
   - **Integrations → Data API**: turn it off. The migrations also enable row level security on every table, so the publishable key can't read them.
2. **Google Cloud**: create an OAuth client (web application) with the redirect URI `https://<project-ref>.supabase.co/auth/v1/callback`, and put its id and secret in Supabase's Google provider. Publish the consent screen; in testing mode only listed testers can sign in.
3. **Render**: if the service already exists, back up its database and set `SUPABASE_URL` **before** deploying this version. Migration `0003` cannot be undone. Otherwise, open https://render.com/deploy?repo=https://github.com/KamaldeepGhotra/Cheffy. `render.yaml` defines `cheffy-api`. Set `DATABASE_URL` (the pooler string), `SUPABASE_URL` (`https://<project-ref>.supabase.co`) and `ALLOWED_ORIGINS` (the Vercel production URL). The API creates its tables and loads the recipe library on first start; check `https://<service>.onrender.com/health` returns `{"status": "ok"}`.
4. **Vercel**: the frontend deploys from the CLI: `cd frontend && vercel --prod`. Set `VITE_API_URL` (the Render URL), `VITE_SUPABASE_URL` and `VITE_SUPABASE_PUBLISHABLE_KEY` as Production environment variables. They are baked in at build time, so changing one takes another `vercel --prod`.

Supabase keeps the accounts of demo visitors. To clear out old ones now and then, run this in its SQL editor:

```sql
delete from auth.users where is_anonymous and created_at < now() - interval '30 days';
```

After merging to `main`: run `vercel --prod` again for frontend changes, since the Vercel project is not connected to Git. Render redeploys by itself only if Auto-Deploy is on in the service's settings; otherwise use **Manual Deploy → Deploy latest commit**.

On the free plans the API sleeps after 15 idle minutes, so the first request after that takes about a minute, and Supabase pauses the project after 7 days without database activity (restore it from the dashboard).

`ALLOWED_ORIGINS` takes exact origins, so Vercel preview deployments are not supported; only the production URL can call the API.
