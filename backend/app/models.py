from sqlalchemy import Boolean, Column, Integer, String, Date, DateTime, Float, ForeignKey, JSON
from sqlalchemy.orm import relationship
from sqlalchemy.sql import false
from datetime import datetime, timezone
from app.db import Base

DEFAULT_RECIPE_SERVINGS = 4


class Household(Base):
    __tablename__ = "households"

    id = Column(Integer, primary_key=True)
    name = Column(String, nullable=False)
    invite_code = Column(String(6), unique=True, nullable=False)
    is_demo = Column(Boolean, nullable=False, default=False)
    created_at = Column(DateTime, nullable=False, default=lambda: datetime.now(timezone.utc))
    # What this kitchen always has, by name. Null until someone changes the usual list.
    basics = Column(JSON(none_as_null=True), nullable=True)


class Profile(Base):
    __tablename__ = "profiles"

    # The person's id at Supabase. Not a foreign key: their users table isn't in our schema.
    id = Column(String(36), primary_key=True)
    display_name = Column(String, nullable=False)
    household_id = Column(Integer, ForeignKey("households.id"), nullable=False, index=True)
    created_at = Column(DateTime, nullable=False, default=lambda: datetime.now(timezone.utc))
    # {"likes": [...], "avoid": [...]}, by the names in app/tastes.py. Null until they answered or skipped.
    tastes = Column(JSON(none_as_null=True), nullable=True)


class Ingredient(Base):
    __tablename__ = "ingredients"

    id = Column(Integer, primary_key=True, index=True)
    name = Column(String, unique=True, nullable=False, index=True)
    category = Column(String, nullable=True)
    default_unit = Column(String, nullable=True)


class InventoryItem(Base):
    __tablename__ = "inventory_items"

    id = Column(Integer, primary_key=True, index=True)
    ingredient_id = Column(Integer, ForeignKey("ingredients.id"), nullable=False)
    household_id = Column(Integer, ForeignKey("households.id"), nullable=False, index=True)
    # Both null when someone has it but didn't say how much. That row is then the only one.
    quantity = Column(Float, nullable=True)
    unit = Column(String, nullable=True)
    added_date = Column(DateTime, default=lambda: datetime.now(timezone.utc))

    ingredient = relationship("Ingredient")


class ShoppingItem(Base):
    __tablename__ = "shopping_items"

    id = Column(Integer, primary_key=True)
    household_id = Column(Integer, ForeignKey("households.id"), nullable=False, index=True)
    # As typed. Not an ingredient, because people also buy paper towels.
    name = Column(String, nullable=False)
    quantity = Column(Float, nullable=True)
    unit = Column(String, nullable=True)
    # Names of the recipes that were missing it. Empty when someone typed it.
    recipes = Column(JSON, nullable=False, default=list)


class Recipe(Base):
    __tablename__ = "recipes"

    id = Column(Integer, primary_key=True, index=True)
    name = Column(String, nullable=False)
    servings = Column(Integer, nullable=False, default=DEFAULT_RECIPE_SERVINGS)
    instructions = Column(String, nullable=False)
    calories = Column(Float, nullable=True)
    protein = Column(Float, nullable=True)
    fat = Column(Float, nullable=True)
    carbs = Column(Float, nullable=True)
    source = Column(String, default="ai_generated")
    # The kitchen that added it. Null means it came with the library and everyone sees it.
    household_id = Column(Integer, ForeignKey("households.id"), nullable=True, index=True)
    source_name = Column(String, nullable=True)
    source_url = Column(String, nullable=True)
    kind = Column(String, nullable=False, default="meal", server_default="meal")
    minutes = Column(Integer, nullable=True)
    servings_estimated = Column(Boolean, nullable=False, default=False, server_default=false())
    # Dropped from a newer library file, but kept because a meal plan may point at it.
    hidden = Column(Boolean, nullable=False, default=False, server_default=false())
    copied_from_id = Column(Integer, ForeignKey("recipes.id", name="fk_recipes_copied_from_id"), nullable=True)
    # Identifies a library recipe across versions of the file, so loading twice changes nothing.
    library_key = Column(String, nullable=True, unique=True, index=True)

    ingredients = relationship(
        "RecipeIngredient",
        back_populates="recipe",
        cascade="all, delete-orphan",
        order_by="RecipeIngredient.position, RecipeIngredient.id",
    )


class RecipeIngredient(Base):
    __tablename__ = "recipe_ingredients"

    id = Column(Integer, primary_key=True, index=True)
    recipe_id = Column(Integer, ForeignKey("recipes.id"), nullable=False, index=True)
    ingredient_id = Column(Integer, ForeignKey("ingredients.id"), nullable=False)
    # Both null when the recipe gives no amount, like "parsley to serve".
    quantity = Column(Float, nullable=True)
    unit = Column(String, nullable=True)
    raw_text = Column(String, nullable=False, default="", server_default="")
    position = Column(Integer, nullable=False, default=0, server_default="0")

    recipe = relationship("Recipe", back_populates="ingredients")
    ingredient = relationship("Ingredient")


class MealPlanEntry(Base):
    __tablename__ = "meal_plan_entries"

    id = Column(Integer, primary_key=True, index=True)
    household_id = Column(Integer, ForeignKey("households.id"), nullable=False, index=True)
    week_start = Column(Date, nullable=False, index=True)
    day = Column(Integer, nullable=True)
    recipe_id = Column(Integer, ForeignKey("recipes.id"), nullable=False)
    servings = Column(Integer, nullable=False, default=1)
    assigned_to_id = Column(String(36), ForeignKey("profiles.id"), nullable=True)
    cooked_at = Column(DateTime, nullable=True)
    # What cooking took out of inventory, so undoing it can put exactly that back.
    cooked_deductions = Column(JSON, nullable=True)

    recipe = relationship("Recipe")
    assigned_to = relationship("Profile")
