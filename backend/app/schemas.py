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


class RecipeSearchRequest(BaseModel):
    query: str
    household_id: str | None = None
    count: int = Field(default=3, ge=1, le=6)


class RecipeIngredientOut(BaseModel):
    ingredient_id: int
    ingredient_name: str
    quantity: float
    unit: str


class RecipeOut(BaseModel):
    id: int
    name: str
    servings: int
    instructions: str
    calories: float | None
    protein: float | None
    fat: float | None
    carbs: float | None
    ingredients: list[RecipeIngredientOut]


class RankedRecipeOut(RecipeOut):
    match_percentage: float
    missing_ingredients: list[str]


class CandidateIngredient(BaseModel):
    name: str
    prep: str = ""
    quantity: float
    unit: str


# A search result. Scored against inventory but not saved, so it has no id until
# the client posts it back to POST /recipes.
class RecipeCandidate(BaseModel):
    name: str
    servings: int
    instructions: str
    ingredients: list[CandidateIngredient]
    calories: float | None = None
    protein: float | None = None
    fat: float | None = None
    carbs: float | None = None
    match_percentage: float
    missing_ingredients: list[str]


class RecipeSaveRequest(BaseModel):
    candidate: RecipeCandidate
    household_id: str | None = None


class RecipeSuggestRequest(BaseModel):
    household_id: str
    count: int = Field(default=3, ge=1, le=6)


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
