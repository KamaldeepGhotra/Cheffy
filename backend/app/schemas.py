from datetime import date, datetime
from typing import Annotated, Literal
from urllib.parse import urlsplit

from pydantic import AfterValidator, BaseModel, Field, StringConstraints, model_validator

from app.tastes import AVOID, CUISINES, DISHES

RecipeKind = Literal["meal", "side", "bread", "dessert", "drink"]


class IngredientMatch(BaseModel):
    id: int
    name: str

    class Config:
        from_attributes = True


class InventoryItemCreate(BaseModel):
    ingredient_name: str
    # Left out when someone just has it and didn't say how much.
    quantity: float | None = Field(default=None, gt=0)
    unit: str = ""


class InventoryItemUpdate(BaseModel):
    # Null means "have it, amount not known".
    quantity: float | None = Field(default=None, gt=0)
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
    # Both null when the amount isn't known.
    quantity: float | None
    unit: str | None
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
    # What isn't in the kitchen, without the kitchen's basics.
    missing: list[str]
    needed: int
    percent: int
    mine: bool
    # Other recipes for nearly the same dish.
    similar: list["RecipeCard"] = []


class RecipeResults(BaseModel):
    results: list[RecipeCard]
    total: int


class RecipeHome(BaseModel):
    # The start of each group. GET /recipes with `group` has the rest.
    for_you: RecipeResults
    shop: RecipeResults
    different: RecipeResults
    more: RecipeResults
    # Only filled while the kitchen is empty.
    starter: list[RecipeCard]
    mine: list[RecipeCard]
    # False until this person said what they like, or skipped it.
    tastes_chosen: bool


class RecipeIngredientOut(BaseModel):
    ingredient_id: int
    ingredient_name: str
    quantity: float | None
    unit: str | None
    raw_text: str
    status: Literal["have", "missing", "basic"]
    # How much is on hand, in this line's unit, when that is less than the recipe asks for.
    # Null when there is enough, or when the two can't be compared.
    have_only: float | None
    # Other kinds of the same thing on hand, like thighs when the recipe wants breasts.
    related: list[str]
    seasoning: bool  # a dried herb, a spice, salt or pepper
    swap: str | None  # what the kitchen can use instead of a seasoning it lacks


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
    # Apart from the others, because they don't change the match.
    missing_seasonings: list[str]
    needed: int
    percent: int
    mine: bool


class DraftLine(BaseModel):
    text: str
    quantity: float | None
    unit: str | None
    name: str
    # Probably misread, so the form asks the person to look at it.
    unclear: bool


# A recipe read from a page, or lines someone typed. Nothing is saved yet.
class Draft(BaseModel):
    name: str = ""
    servings: int | None = None
    minutes: int | None = None
    ingredients: list[DraftLine] = []
    steps: list[str] = []
    calories: float | None = None
    protein: float | None = None
    fat: float | None = None
    carbs: float | None = None
    source_url: str | None = None
    source_name: str | None = None


class RecipePreviewRequest(BaseModel):
    """Either a link to read, or ingredient lines someone typed."""
    url: str | None = Field(default=None, max_length=2000)
    ingredients: list[Annotated[str, Field(max_length=500)]] = Field(default=[], max_length=100)


def _web_link(value: str) -> str:
    parts = urlsplit(value)
    if parts.scheme not in ("http", "https") or not parts.hostname:
        raise ValueError("Only links to web pages can be saved")
    return value


def _filled(values: list[str]) -> list[str]:
    # One line each: steps are stored separated by line breaks.
    return [text for text in (" ".join(value.split()) for value in values) if text]


class RecipeSave(BaseModel):
    name: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=200)]
    kind: RecipeKind = "meal"
    servings: int = Field(ge=1, le=100)
    minutes: int | None = Field(default=None, ge=1, le=20_000)
    ingredients: Annotated[
        list[Annotated[str, Field(max_length=500)]], AfterValidator(_filled), Field(min_length=1, max_length=100)]
    steps: Annotated[list[Annotated[str, Field(max_length=2000)]], AfterValidator(_filled), Field(max_length=100)] = []
    source_url: Annotated[str, Field(max_length=2000), AfterValidator(_web_link)] | None = None
    # Per serving, as the page stated them.
    calories: float | None = Field(default=None, ge=0)
    protein: float | None = Field(default=None, ge=0)
    fat: float | None = Field(default=None, ge=0)
    carbs: float | None = Field(default=None, ge=0)


class BasicOut(BaseModel):
    name: str
    on: bool


class BasicUpdate(BaseModel):
    name: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=50)]
    on: bool


class StockNote(BaseModel):
    name: str
    quantity: float
    unit: str


class PlanLine(BaseModel):
    ingredient_id: int
    name: str
    # Both null when no recipe gives an amount.
    quantity: float | None
    unit: str | None
    recipes: list[str] = []
    # Stock in units that can't be compared with this line, e.g. "1 bag" against cups.
    also_have: list[StockNote] = []


class ShoppingItemOut(BaseModel):
    id: int
    name: str
    quantity: float | None
    unit: str | None
    recipes: list[str]

    class Config:
        from_attributes = True


class ShoppingList(BaseModel):
    items: list[ShoppingItemOut]
    # What planned meals still need, beyond the groceries and the items above.
    plan: list[PlanLine]


class ShoppingLine(BaseModel):
    name: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=100)]
    quantity: float | None = Field(default=None, gt=0)
    unit: str | None = Field(default=None, max_length=50)
    recipes: list[Annotated[str, Field(max_length=200)]] = Field(default=[], max_length=50)


class Buy(BaseModel):
    """Either an item on the list, or what a planned meal needs."""
    item_id: int | None = None
    line: ShoppingLine | None = None

    @model_validator(mode="after")
    def require_one(self):
        if (self.item_id is None) == (self.line is None):
            raise ValueError("Send either item_id or line")
        return self


class Bought(BaseModel):
    """What buying changed. Send it back to undo it."""
    # The item that left the list. Null for a planned meal's line, which comes back by itself.
    line: ShoppingLine | None
    # The row in the groceries it went into. Null when it isn't food.
    grocery_id: int | None
    added: float | None = Field(gt=0)
    was: Literal["new", "unknown", "amount"]


class MealPlanEntryCreate(BaseModel):
    week_start: date
    day: int | None = Field(default=None, ge=0, le=6)
    recipe_id: int
    servings: int = Field(default=1, ge=1)
    assigned_to_id: str | None = None


class MealPlanEntryOut(BaseModel):
    id: int
    week_start: date
    day: int | None
    recipe_id: int
    recipe_name: str
    servings: int
    assigned_to_id: str | None
    assigned_to_name: str | None
    cooked_at: datetime | None


class CookRecipe(BaseModel):
    recipe_id: int
    # Today, on the caller's own calendar.
    week_start: date
    day: int = Field(ge=0, le=6)


class ItemToCheck(BaseModel):
    item_id: int
    name: str


class CookResult(BaseModel):
    entry: MealPlanEntryOut
    # Whether the meal was planned before. If not, undoing it should remove it too.
    planned: bool
    # Groceries it used without knowing how much is left, to ask if they are used up.
    check: list[ItemToCheck]


class UsedUp(BaseModel):
    item_id: int


class MealPlanEntryUpdate(BaseModel):
    day: int | None = Field(default=None, ge=0, le=6)
    servings: int = Field(default=None, ge=1)
    assigned_to_id: str | None = None

    @model_validator(mode="after")
    def require_a_field(self):
        if not self.model_fields_set:
            raise ValueError("Send at least one of day, servings or assigned_to_id")
        return self


Name = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=50)]


class MeUpdate(BaseModel):
    display_name: Name


class HouseholdUpdate(BaseModel):
    name: Name


class TastesOut(BaseModel):
    # Everything there is to pick from.
    cuisines: list[str]
    dishes: list[str]
    avoidable: list[str]
    # What this person picked.
    likes: list[str]
    avoid: list[str]


class TastesUpdate(BaseModel):
    likes: list[Literal[*CUISINES, *DISHES]] = Field(max_length=50)
    avoid: list[Literal[*AVOID]] = Field(max_length=50)


class MemberOut(BaseModel):
    id: str
    display_name: str


class KitchenOut(BaseModel):
    id: int
    name: str
    invite_code: str | None  # null for a demo kitchen
    members: list[MemberOut]
    # Whether joining another kitchen has to ask about bringing things.
    has_items: bool


class MeOut(BaseModel):
    id: str
    display_name: str
    is_demo: bool
    kitchen: KitchenOut


class InvitePreview(BaseModel):
    kitchen_name: str
    member_names: list[str]


class JoinRequest(BaseModel):
    code: str = Field(max_length=50)
    # Left out when there is nothing to bring, or the old kitchen is shared and keeps its things.
    bring_items: bool | None = None
