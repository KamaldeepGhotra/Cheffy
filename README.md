# Cheffy

Meal prep for a household: a shared inventory of what is in the kitchen, a library of about 3,000 recipes ranked by what is on hand, a weekly meal plan, and a grocery list that is the recipes you picked minus what you already have.

Backend: FastAPI + SQLAlchemy in `backend/`. Frontend: React + Vite in `frontend/`. Designs live in `docs/superpowers/specs/`.

## Run it locally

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

Open http://localhost:5173. The frontend talks to http://localhost:8000 unless `VITE_API_URL` says otherwise. No API keys are needed; `.env.example` lists the optional settings.

If another app already uses those ports, pick others and tell each side about the other:

```bash
ALLOWED_ORIGINS=http://localhost:5180 uvicorn app.main:app --reload --port 8010   # in backend/
VITE_API_URL=http://localhost:8010 npm run dev -- --port 5180                     # in frontend/
```

Tests: `cd backend && python -m pytest` and `cd frontend && npm test`.

## The recipe library

`backend/app/library/library.json.gz` holds 3,078 recipes from the [Wikibooks Cookbook](https://en.wikibooks.org/wiki/Cookbook:Table_of_Contents) (CC BY-SA 4.0) and [Public Domain Recipes](https://publicdomainrecipes.com) (Unlicense), with nutrition worked out from USDA FoodData Central. [LICENCE.md](backend/app/library/LICENCE.md) has the details. The file is built offline by [`tools/library/`](tools/library/README.md), so none of that code or data runs on the server.

You can add your own recipes by hand or from a link. Links work on sites that publish schema.org recipe data; the server only opens public addresses.

Nutrition is only shown when a recipe states its servings and nearly all of its ingredients have a known weight. That is about 250 recipes, so the nutrition filters return few results.

Measured on an Apple laptop with 40 items in the kitchen:

| | Measured | Limit |
|---|---|---|
| Recipes tab, API response | 10 ms (120 ms the first time) | 200 ms |
| Search, API response | 7 ms | 200 ms |
| Server memory with the library loaded | 103 MB | 200 MB |
| Library file | 1.2 MB | 3 MB |
| Frontend JavaScript, compressed | 58 KB | 60 KB |

## Things that bite

- **Run `alembic upgrade head` after pulling a schema change.** A stale file shows up as `OperationalError` about a missing column. Schema changes are migrations in `backend/alembic/versions/`.
- **A database from before migrations needs `alembic stamp 0001` once, before the first upgrade.** Otherwise the upgrade tries to create tables that already exist. Back it up first. This applies to a hosted database too.
- **Restart the server after loading a new library.** It keeps the recipes in memory.
- **`uvicorn --reload` has been unreliable here.** If a backend change does not seem to take effect, stop the server fully and start it again before debugging anything else.
- **A new table on the hosted database** needs `alter table ... enable row level security` in the Supabase SQL editor.

## Deploy

One shared database, one API, one frontend URL: Supabase project `cheffy` (us-east-2), Render service `cheffy-api` (Ohio, free plan), and a Vercel project that still has to be created on Kam's account (the first one was on a former collaborator's).

1. **Supabase**: create the project in us-east-2 so it sits next to the API. Open **Connect → Session pooler** and copy that string, host included (user `postgres.<project-ref>`, port 5432; the host cannot be worked out from the region). Not the direct `db.<ref>.supabase.co` string: it is IPv6-only and Render is IPv4-only.
2. **Render**: open https://render.com/deploy?repo=https://github.com/KamaldeepGhotra/Cheffy. `render.yaml` defines `cheffy-api`. Set `DATABASE_URL` (the pooler string) and `ALLOWED_ORIGINS` (the Vercel production URL). The API creates its tables and loads the recipe library on first start; check `https://<service>.onrender.com/health` returns `{"status": "ok"}`.
3. **Lock down Supabase's Data API**: once the tables exist, enable row level security on every table (no policies needed) and turn off **Integrations → Data API → Enable Data API**. The API connects as `postgres`, which bypasses RLS; without this step the tables can be reachable with the project's public anon key.
4. **Vercel**: the frontend deploys from the CLI: `cd frontend && vercel --prod`. `VITE_API_URL` (the Render URL) is set as a Production environment variable on the project and baked in at build time, so changing it takes another `vercel --prod`.

After merging to `main`: run `vercel --prod` again for frontend changes, since the Vercel project is not connected to Git. Render redeploys by itself only if Auto-Deploy is on in the service's settings; otherwise use **Manual Deploy → Deploy latest commit**.

On the free plans the API sleeps after 15 idle minutes, so the first request after that takes about a minute, and Supabase pauses the project after 7 days without database activity (restore it from the dashboard).

`ALLOWED_ORIGINS` takes exact origins, so Vercel preview deployments are not supported; only the production URL can call the API.
