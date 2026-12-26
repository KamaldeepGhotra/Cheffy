from datetime import date, datetime
import pytest
from app.models import Ingredient, MealPlanEntry, Recipe, RecipeIngredient, InventoryItem
from tests.conftest import HOME


def week_list(client, db_session, servings):
    """Plan these servings of each recipe for a week and ask for its list."""
    db_session.add_all(
        MealPlanEntry(household_id=HOME, week_start=date(2026, 9, 7), recipe_id=recipe_id, servings=count)
        for recipe_id, count in servings.items())
    db_session.commit()
    return client.get("/grocery-list", params={"week_start": "2026-09-07"})


def test_grocery_list_splits_have_and_need(client, db_session):
    chicken = Ingredient(name="chicken breast")
    rice = Ingredient(name="white rice")
    db_session.add_all([chicken, rice])
    db_session.flush()

    recipe = Recipe(name="Chicken Fried Rice", instructions="cook it")
    db_session.add(recipe)
    db_session.flush()

    db_session.add_all([
        RecipeIngredient(recipe_id=recipe.id, ingredient_id=chicken.id, quantity=1, unit="lb"),
        RecipeIngredient(recipe_id=recipe.id, ingredient_id=rice.id, quantity=2, unit="cup"),
    ])
    db_session.add(InventoryItem(ingredient_id=rice.id, household_id=HOME, quantity=3, unit="cup"))
    db_session.commit()

    response = week_list(client, db_session, {recipe.id: 1})

    assert response.status_code == 200
    body = response.json()

    have_names = {line["ingredient_name"] for line in body["have"]}
    need_names = {line["ingredient_name"] for line in body["need"]}

    assert "white rice" in have_names
    assert "chicken breast" in need_names


def test_grocery_list_need_quantity_reflects_deficit(client, db_session):
    chicken = Ingredient(name="chicken breast")
    db_session.add(chicken)
    db_session.flush()

    recipe = Recipe(name="Grilled Chicken", servings=4, instructions="cook it")
    db_session.add(recipe)
    db_session.flush()

    db_session.add(RecipeIngredient(recipe_id=recipe.id, ingredient_id=chicken.id, quantity=3, unit="lb"))
    db_session.add(InventoryItem(ingredient_id=chicken.id, household_id=HOME, quantity=1, unit="lb"))
    db_session.commit()

    response = week_list(client, db_session, {recipe.id: 4})

    assert response.status_code == 200
    body = response.json()

    # 3 lb feeds the whole 4-serving recipe, all 4 wanted, 1 lb on hand.
    need_line = next(line for line in body["need"] if line["ingredient_name"] == "chicken breast")
    assert need_line["needed"] == 2


def test_grocery_list_servings_multiplier_scales_needed_quantity(client, db_session):
    rice = Ingredient(name="white rice")
    db_session.add(rice)
    db_session.flush()

    recipe = Recipe(name="Rice Bowl", servings=4, instructions="cook it")
    db_session.add(recipe)
    db_session.flush()

    db_session.add(RecipeIngredient(recipe_id=recipe.id, ingredient_id=rice.id, quantity=2, unit="cup"))
    db_session.add(InventoryItem(ingredient_id=rice.id, household_id=HOME, quantity=1, unit="cup"))
    db_session.commit()

    response = week_list(client, db_session, {recipe.id: 8})

    assert response.status_code == 200
    body = response.json()

    # 2 cups feeds 4, so 8 portions needs 4 cups; 1 cup on hand leaves 3.
    need_line = next(line for line in body["need"] if line["ingredient_name"] == "white rice")
    assert need_line["needed"] == 3


def test_grocery_list_aggregates_same_ingredient_across_recipes(client, db_session):
    chicken = Ingredient(name="chicken breast")
    db_session.add(chicken)
    db_session.flush()

    recipe_one = Recipe(name="Chicken Stir Fry", servings=4, instructions="cook it")
    recipe_two = Recipe(name="Chicken Soup", servings=4, instructions="cook it")
    db_session.add_all([recipe_one, recipe_two])
    db_session.flush()

    db_session.add_all([
        RecipeIngredient(recipe_id=recipe_one.id, ingredient_id=chicken.id, quantity=1, unit="lb"),
        RecipeIngredient(recipe_id=recipe_two.id, ingredient_id=chicken.id, quantity=2, unit="lb"),
    ])
    db_session.add(InventoryItem(ingredient_id=chicken.id, household_id=HOME, quantity=1, unit="lb"))
    db_session.commit()

    response = week_list(client, db_session, {recipe_one.id: 4, recipe_two.id: 4})

    assert response.status_code == 200
    body = response.json()

    need_line = next(line for line in body["need"] if line["ingredient_name"] == "chicken breast")
    assert need_line["needed"] == 2


def test_grocery_list_nets_out_singular_and_plural_units(client, db_session):
    rice = Ingredient(name="white rice")
    db_session.add(rice)
    db_session.flush()

    one = Recipe(name="Rice Bowl", servings=4, instructions="cook it")
    two = Recipe(name="Fried Rice", servings=4, instructions="cook it")
    db_session.add_all([one, two])
    db_session.flush()
    db_session.add_all([
        RecipeIngredient(recipe_id=one.id, ingredient_id=rice.id, quantity=2, unit="cup"),
        RecipeIngredient(recipe_id=two.id, ingredient_id=rice.id, quantity=1, unit="cups"),
    ])
    db_session.commit()

    body = week_list(client, db_session, {one.id: 4, two.id: 4}).json()

    rice_lines = [line for line in body["need"] if line["ingredient_name"] == "white rice"]
    assert len(rice_lines) == 1
    assert rice_lines[0]["needed"] == 3
    assert rice_lines[0]["unit"] == "cup"
    assert sorted(rice_lines[0]["recipes"]) == ["Fried Rice", "Rice Bowl"]


def test_week_grocery_list_includes_planned_meals_that_have_no_day(client, db_session):
    chicken = Ingredient(name="chicken breast")
    db_session.add(chicken)
    db_session.flush()
    recipe = Recipe(name="Grilled Chicken", servings=4, instructions="cook it")
    db_session.add(recipe)
    db_session.flush()
    db_session.add(RecipeIngredient(recipe_id=recipe.id, ingredient_id=chicken.id, quantity=2, unit="lb"))
    # day is None: picked for the week but not scheduled onto a day yet.
    db_session.add(MealPlanEntry(
        household_id=HOME, week_start=date(2026, 9, 7), day=None,
        recipe_id=recipe.id, servings=4,
    ))
    db_session.commit()

    body = client.get("/grocery-list", params={"week_start": "2026-09-07"}).json()

    need_line = next(line for line in body["need"] if line["ingredient_name"] == "chicken breast")
    assert need_line["needed"] == 2
    assert need_line["recipes"] == ["Grilled Chicken"]
    assert need_line["ingredient_id"] == chicken.id


def test_week_grocery_list_sums_servings_across_entries(client, db_session):
    chicken = Ingredient(name="chicken breast")
    db_session.add(chicken)
    db_session.flush()
    recipe = Recipe(name="Grilled Chicken", servings=4, instructions="cook it")
    db_session.add(recipe)
    db_session.flush()
    db_session.add(RecipeIngredient(recipe_id=recipe.id, ingredient_id=chicken.id, quantity=4, unit="lb"))
    # Same recipe twice in one week: 2 portions on Monday, 2 planned with no day = 4 portions total.
    db_session.add_all([
        MealPlanEntry(household_id=HOME, week_start=date(2026, 9, 7), day=0,
                      recipe_id=recipe.id, servings=2, assigned_to_id="kam"),
        MealPlanEntry(household_id=HOME, week_start=date(2026, 9, 7), day=None,
                      recipe_id=recipe.id, servings=2),
    ])
    db_session.commit()

    body = client.get("/grocery-list", params={"week_start": "2026-09-07"}).json()

    need_line = next(line for line in body["need"] if line["ingredient_name"] == "chicken breast")
    assert need_line["needed"] == 4


def test_week_grocery_list_ignores_other_weeks(client, db_session):
    chicken = Ingredient(name="chicken breast")
    db_session.add(chicken)
    db_session.flush()
    recipe = Recipe(name="Grilled Chicken", servings=4, instructions="cook it")
    db_session.add(recipe)
    db_session.flush()
    db_session.add(RecipeIngredient(recipe_id=recipe.id, ingredient_id=chicken.id, quantity=4, unit="lb"))
    db_session.add(MealPlanEntry(household_id=HOME, week_start=date(2026, 9, 14), day=0,
                                 recipe_id=recipe.id, servings=4, assigned_to_id="kam"))
    db_session.commit()

    body = client.get("/grocery-list", params={"week_start": "2026-09-07"}).json()

    assert body["need"] == []
    assert body["have"] == []


THIS_WEEK = date(2026, 9, 7)
NEXT_WEEK = date(2026, 9, 14)


def seed_meal(db_session, ingredients, weeks=(THIS_WEEK,), on_hand=(), name="Curry"):
    """A 4-serving recipe planned at 4 servings in each week. Rows are (name, quantity, unit)."""
    def ingredient(ingredient_name):
        found = db_session.query(Ingredient).filter_by(name=ingredient_name).first()
        if not found:
            found = Ingredient(name=ingredient_name)
            db_session.add(found)
            db_session.flush()
        return found.id

    recipe = Recipe(name=name, servings=4, instructions="cook it")
    db_session.add(recipe)
    db_session.flush()
    for row_name, quantity, unit in ingredients:
        db_session.add(RecipeIngredient(
            recipe_id=recipe.id, ingredient_id=ingredient(row_name), quantity=quantity, unit=unit))
    for row_name, quantity, unit in on_hand:
        db_session.add(InventoryItem(
            ingredient_id=ingredient(row_name), household_id=HOME, quantity=quantity, unit=unit))
    entries = [
        MealPlanEntry(household_id=HOME, week_start=week, recipe_id=recipe.id, servings=4)
        for week in weeks
    ]
    db_session.add_all(entries)
    db_session.commit()
    return entries


def grocery(client, week=THIS_WEEK, current_week=None):
    params = {"week_start": week.isoformat()}
    if current_week:
        params["current_week"] = current_week.isoformat()
    return client.get("/grocery-list", params=params).json()


def test_pounds_on_hand_cover_grams_needed(client, db_session):
    seed_meal(db_session, [("chicken", 800, "g")], on_hand=[("chicken", 2, "lb")])
    body = grocery(client)
    assert body["need"] == []
    assert [(l["needed"], l["unit"]) for l in body["have"]] == [(800, "g")]


def test_shortfall_is_in_the_recipe_unit(client, db_session):
    seed_meal(db_session, [("chicken", 800, "g")], on_hand=[("chicken", 1, "lb")])
    [line] = grocery(client)["need"]
    assert line["needed"] == pytest.approx(346.4, abs=0.1)
    assert line["unit"] == "g"


@pytest.mark.parametrize(("grams", "bucket"), [(910, "have"), (930, "need")])
def test_within_one_percent_is_enough(client, db_session, grams, bucket):
    seed_meal(db_session, [("chicken", grams, "g")], on_hand=[("chicken", 2, "lb")])
    assert len(grocery(client)[bucket]) == 1


def test_same_ingredient_in_two_units_is_one_line(client, db_session):
    seed_meal(db_session, [("chicken", 200, "g"), ("chicken", 1, "lb")])
    [line] = grocery(client)["need"]
    assert line["needed"] == pytest.approx(653.6, abs=0.1)
    assert line["unit"] == "g"
    assert line["recipes"] == ["Curry"]


def test_uncomparable_stock_is_noted(client, db_session):
    seed_meal(db_session, [("rice", 2, "cup"), ("salt", 1, "tsp")], on_hand=[("rice", 1, "bag")])
    body = grocery(client)
    [rice], [salt] = body["need"], body["check"]
    assert (rice["needed"], rice["unit"]) == (2, "cup")
    assert rice["also_have"] == [{"name": "rice", "quantity": 1, "unit": "bag"}]
    assert salt["also_have"] == []


def test_cooked_meals_are_not_bought_for(client, db_session):
    [entry] = seed_meal(db_session, [("chicken", 800, "g")])
    entry.cooked_at = datetime(2026, 9, 8)
    db_session.commit()
    assert grocery(client) == {"have": [], "need": [], "check": []}


def test_later_week_reserves_stock_for_earlier_uncooked_meals(client, db_session):
    this_week, _ = seed_meal(
        db_session, [("chicken", 800, "g")], weeks=(THIS_WEEK, NEXT_WEEK), on_hand=[("chicken", 800, "g")])

    [line] = grocery(client, NEXT_WEEK, current_week=THIS_WEEK)["need"]
    assert line["needed"] == 800

    this_week.cooked_at = datetime(2026, 9, 8)
    db_session.commit()
    assert grocery(client, NEXT_WEEK, current_week=THIS_WEEK)["need"] == []


def test_reservation_stops_at_zero(client, db_session):
    seed_meal(db_session, [("chicken", 800, "g")], weeks=(THIS_WEEK, NEXT_WEEK), on_hand=[("chicken", 100, "g")])
    [line] = grocery(client, NEXT_WEEK, current_week=THIS_WEEK)["need"]
    assert line["needed"] == 800


def test_past_uncooked_meals_reserve_nothing(client, db_session):
    seed_meal(db_session, [("chicken", 800, "g")], weeks=(THIS_WEEK, NEXT_WEEK), on_hand=[("chicken", 800, "g")])
    assert grocery(client, NEXT_WEEK, current_week=NEXT_WEEK)["need"] == []


def names(lines):
    return [line["ingredient_name"] for line in lines]


def test_basics_are_never_bought(client, db_session):
    seed_meal(
        db_session,
        [("olive oil", 2, "tbsp"), ("flour", 500, "g"), ("salt", 1, "tsp"), ("ground cumin", 1, "tsp"),
         ("water", 2, "cup"), ("rice", 1, "cup")],
        on_hand=[("flour", 200, "g"), ("salt", 1, "box")],
    )
    body = grocery(client)
    assert names(body["need"]) == ["olive oil", "rice"]
    assert names(body["check"]) == ["flour", "salt", "ground cumin"]
    assert body["have"] == []


def test_having_an_unknown_amount_is_enough(client, db_session):
    seed_meal(db_session, [("rice", 2, "cup"), ("parsley", None, None)], on_hand=[("rice", None, None), ("parsley", None, None)])
    body = grocery(client)
    assert (names(body["have"]), body["need"]) == (["rice", "parsley"], [])
    assert body["have"][0]["also_have"] == []


def test_line_without_an_amount(client, db_session):
    seed_meal(db_session, [("parsley", None, None), ("lemon", None, None)], on_hand=[("lemon", 1, "each")])
    body = grocery(client)
    [parsley], [lemon] = body["need"], body["have"]
    assert (parsley["ingredient_name"], parsley["needed"], parsley["unit"]) == ("parsley", None, None)
    assert lemon["ingredient_name"] == "lemon"


def test_line_without_an_amount_joins_one_that_has_it(client, db_session):
    seed_meal(db_session, [("parsley", None, None)], name="Soup")
    seed_meal(db_session, [("fresh parsley", 1, "bunch")], name="Salad")
    [line] = grocery(client)["need"]
    assert (line["needed"], line["unit"]) == (1, "bunch")
    assert sorted(line["recipes"]) == ["Salad", "Soup"]


def test_another_name_for_the_same_thing_is_covered(client, db_session):
    seed_meal(db_session, [("chicken breast", 400, "g")], on_hand=[("chicken", 500, "g")])
    assert names(grocery(client)["have"]) == ["chicken breast"]
