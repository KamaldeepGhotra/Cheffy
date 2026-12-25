from typing import Literal

from pydantic import BaseModel, Field, model_validator
from datetime import date, datetime


class IngredientMatch(BaseModel):
    id: int
    name: str
    score: float


class InventoryItemCreate(BaseModel):
    household_id: str
    ingredient_name: str
    quantity: float = Field(gt=0)
    unit: str


class InventoryItemUpdate(BaseModel):
    quantity: float = Field(default=None, gt=0)
    unit: str = None

    @model_validator(mode="after")
    def require_a_field(self):
        if not self.model_fields_set:
            raise ValueError("Send at least one of quantity or unit")
        return self


class InventoryItemOut(BaseModel):
    id: int
    ingredient_id: int
    ingredient_name: str
    household_id: str
    quantity: float
    unit: str
    added_date: datetime

    class Config:
        from_attributes = True


class RecipeCard(BaseModel):
    id: int
    name: str
    kind: str
    minutes: int | None
    servings: int
    # True when the source didn't say, so the app shows "about 4".
    servings_estimated: bool
    calories: float | None
    protein: float | None
    # What isn't in the kitchen, without staples like salt and oil.
    missing: list[str]
    uses: int
    mine: bool


class RecipeResults(BaseModel):
    results: list[RecipeCard]
    total: int


class RecipeHome(BaseModel):
    cook_now: list[RecipeCard]
    small_shop: list[RecipeCard]
    # Only filled while the kitchen is empty.
    starter: list[RecipeCard]
    mine: list[RecipeCard]


class RecipeIngredientOut(BaseModel):
    ingredient_id: int
    ingredient_name: str
    quantity: float | None
    unit: str | None
    raw_text: str
    status: Literal["have", "missing", "staple"]
    # Other kinds of the same thing on hand, like thighs when the recipe wants breasts.
    related: list[str]


class RecipeOut(BaseModel):
    id: int
    name: str
    kind: str
    minutes: int | None
    servings: int
    servings_estimated: bool
    calories: float | None
    protein: float | None
    fat: float | None
    carbs: float | None
    source_name: str | None
    source_url: str | None
    steps: list[str]
    ingredients: list[RecipeIngredientOut]
    missing: list[str]
    mine: bool


class GroceryListRequest(BaseModel):
    household_id: str
    recipe_ids: list[int]
    servings: dict[int, int]


class StockNote(BaseModel):
    name: str
    quantity: float
    unit: str


class GroceryLine(BaseModel):
    ingredient_id: int
    ingredient_name: str
    # Both null when no recipe gives an amount.
    needed: float | None
    unit: str | None
    recipes: list[str] = []
    # Stock in units that can't be compared with this line, e.g. "1 bag" against cups.
    also_have: list[StockNote] = []


class GroceryListResponse(BaseModel):
    have: list[GroceryLine]
    need: list[GroceryLine]
    # Staples like salt and oil that aren't in inventory: probably there, just not tracked.
    check: list[GroceryLine]


class MealPlanEntryCreate(BaseModel):
    household_id: str
    week_start: date
    day: int | None = Field(default=None, ge=0, le=6)
    recipe_id: int
    servings: int = Field(default=1, ge=1)
    assigned_to: str | None = None


class MealPlanEntryOut(BaseModel):
    id: int
    week_start: date
    day: int | None
    recipe_id: int
    recipe_name: str
    servings: int
    assigned_to: str | None
    cooked_at: datetime | None


class CookResult(BaseModel):
    entry: MealPlanEntryOut
    # Ingredients whose stock could not be converted, for a person to look at.
    check: list[str]


class MealPlanEntryUpdate(BaseModel):
    day: int | None = Field(default=None, ge=0, le=6)
    servings: int = Field(default=None, ge=1)
    assigned_to: str | None = None

    @model_validator(mode="after")
    def require_a_field(self):
        if not self.model_fields_set:
            raise ValueError("Send at least one of day, servings or assigned_to")
        return self
