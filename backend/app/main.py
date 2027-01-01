import os
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from app.routers import basics, households, ingredients, inventory, me, meal_plan, recipes, shopping, tastes


# Alembic owns the schema: run `alembic upgrade head` before starting.
app = FastAPI(title="Cheffy API")
# Comma-separated browser origins, e.g. the Vercel production URL. Defaults to the Vite dev server.
allowed_origins = [
    origin.strip()
    for origin in os.environ.get("ALLOWED_ORIGINS", "http://localhost:5173").split(",")
    if origin.strip()
]
app.add_middleware(
    CORSMiddleware,
    allow_origins=allowed_origins,
    allow_methods=["*"],
    allow_headers=["*"],
)
app.include_router(me.router)
app.include_router(tastes.router)
app.include_router(households.router)
app.include_router(basics.router)
app.include_router(basics.seasonings)
app.include_router(ingredients.router)
app.include_router(inventory.router)
app.include_router(recipes.router)
app.include_router(shopping.router)
app.include_router(meal_plan.router)


@app.get("/health")
def health_check():
    return {"status": "ok"}
