from app.models import Recipe


def seed_recipe(db_session, name="Chicken Fried Rice"):
    recipe = Recipe(name=name, instructions="cook it")
    db_session.add(recipe)
    db_session.commit()
    return recipe


def test_add_and_list_entries_for_a_week(client, db_session):
    recipe = seed_recipe(db_session)
    created = client.post("/meal-plan", json={
        "week_start": "2026-09-14",
        "day": 2,
        "recipe_id": recipe.id,
        "servings": 2,
        "assigned_to_id": "sam",
    })
    assert created.status_code == 201
    assert created.json()["recipe_name"] == "Chicken Fried Rice"

    listed = client.get("/meal-plan", params={"week_start": "2026-09-14"})
    assert listed.status_code == 200
    body = listed.json()
    assert len(body) == 1
    assert body[0]["day"] == 2
    assert body[0]["assigned_to_name"] == "Sam"
    assert body[0]["servings"] == 2


def test_entries_are_scoped_to_week_and_household(client, other_client, db_session):
    recipe = seed_recipe(db_session)
    for who, week in [(client, "2026-09-14"), (client, "2026-09-21"), (other_client, "2026-09-14")]:
        added = who.post("/meal-plan", json={
            "week_start": week, "day": 0, "recipe_id": recipe.id, "servings": 1,
        })
        assert added.status_code == 201

    body = client.get("/meal-plan", params={"week_start": "2026-09-14"}).json()
    assert len(body) == 1


def test_entries_come_back_ordered_by_day(client, db_session):
    recipe = seed_recipe(db_session)
    for day in [5, 0, 3]:
        client.post("/meal-plan", json={
            "week_start": "2026-09-14", "day": day,
            "recipe_id": recipe.id, "servings": 1, "assigned_to_id": "kam",
        })

    body = client.get("/meal-plan", params={"week_start": "2026-09-14"}).json()
    assert [e["day"] for e in body] == [0, 3, 5]


def test_rejects_unknown_recipe_and_bad_day(client, db_session):
    recipe = seed_recipe(db_session)
    missing = client.post("/meal-plan", json={
        "week_start": "2026-09-14", "day": 0,
        "recipe_id": 999, "servings": 1, "assigned_to_id": "kam",
    })
    assert missing.status_code == 404

    bad_day = client.post("/meal-plan", json={
        "week_start": "2026-09-14", "day": 7,
        "recipe_id": recipe.id, "servings": 1, "assigned_to_id": "kam",
    })
    assert bad_day.status_code == 422


def test_delete_entry(client, db_session):
    recipe = seed_recipe(db_session)
    entry_id = client.post("/meal-plan", json={
        "week_start": "2026-09-14", "day": 0,
        "recipe_id": recipe.id, "servings": 1, "assigned_to_id": "kam",
    }).json()["id"]

    assert client.delete(f"/meal-plan/{entry_id}").status_code == 204
    assert client.delete(f"/meal-plan/{entry_id}").status_code == 404
    assert client.get("/meal-plan", params={"week_start": "2026-09-14"}).json() == []


def test_planned_entry_has_no_day_until_scheduled(client, db_session):
    recipe = seed_recipe(db_session)
    created = client.post("/meal-plan", json={
        "week_start": "2026-09-14", "recipe_id": recipe.id,
    })
    assert created.status_code == 201
    body = created.json()
    assert body["day"] is None
    assert body["assigned_to_id"] is None
    assert body["servings"] == 1

    scheduled = client.patch(f"/meal-plan/{body['id']}", json={"day": 2, "assigned_to_id": "sam"})
    assert scheduled.status_code == 200
    assert scheduled.json()["day"] == 2
    assert scheduled.json()["assigned_to_name"] == "Sam"
    assert scheduled.json()["servings"] == 1

    listed = client.get("/meal-plan", params={"week_start": "2026-09-14"}).json()
    assert [e["day"] for e in listed] == [2]


def test_patch_day_null_returns_entry_to_planned_and_absent_fields_stay(client, db_session):
    recipe = seed_recipe(db_session)
    entry_id = client.post("/meal-plan", json={
        "week_start": "2026-09-14", "day": 3,
        "recipe_id": recipe.id, "servings": 2, "assigned_to_id": "kam",
    }).json()["id"]

    unscheduled = client.patch(f"/meal-plan/{entry_id}", json={"day": None})
    assert unscheduled.status_code == 200
    assert unscheduled.json()["day"] is None
    assert unscheduled.json()["assigned_to_name"] == "Kam"

    bumped = client.patch(f"/meal-plan/{entry_id}", json={"servings": 3})
    assert bumped.json()["servings"] == 3
    assert bumped.json()["day"] is None
    assert bumped.json()["assigned_to_name"] == "Kam"


def test_planned_entries_come_first_then_by_day(client, db_session):
    recipe = seed_recipe(db_session)
    ids = {}
    for label, day in [("sat", 5), ("planned-a", None), ("mon", 0), ("planned-b", None)]:
        ids[label] = client.post("/meal-plan", json={
            "week_start": "2026-09-14", "day": day, "recipe_id": recipe.id,
        }).json()["id"]

    body = client.get("/meal-plan", params={"week_start": "2026-09-14"}).json()
    assert [e["id"] for e in body] == [ids["planned-a"], ids["planned-b"], ids["mon"], ids["sat"]]


def test_patch_rejects_empty_body_bad_values_and_unknown_id(client, db_session):
    recipe = seed_recipe(db_session)
    entry_id = client.post("/meal-plan", json={
        "week_start": "2026-09-14", "recipe_id": recipe.id,
    }).json()["id"]

    assert client.patch(f"/meal-plan/{entry_id}", json={}).status_code == 422
    assert client.patch(f"/meal-plan/{entry_id}", json={"servings": None}).status_code == 422
    assert client.patch(f"/meal-plan/{entry_id}", json={"servings": 0}).status_code == 422
    assert client.patch(f"/meal-plan/{entry_id}", json={"day": 7}).status_code == 422
    assert client.patch("/meal-plan/999", json={"servings": 2}).status_code == 404
