import pytest


def test_add_and_list_inventory_item(client):
    create_response = client.post("/inventory", json={
        "ingredient_name": "chicken breast",
        "quantity": 2,
        "unit": "lb",
    })
    assert create_response.status_code == 201
    body = create_response.json()
    assert body["ingredient_name"] == "chicken breast"
    assert body["quantity"] == 2

    list_response = client.get("/inventory")
    assert list_response.status_code == 200
    items = list_response.json()
    assert len(items) == 1
    assert items[0]["ingredient_name"] == "chicken breast"


def test_delete_inventory_item(client):
    create_response = client.post("/inventory", json={
        "ingredient_name": "rice",
        "quantity": 1,
        "unit": "bag",
    })
    item_id = create_response.json()["id"]

    delete_response = client.delete(f"/inventory/{item_id}")
    assert delete_response.status_code == 204

    list_response = client.get("/inventory")
    assert list_response.json() == []


def add(client, name, quantity, unit):
    return client.post("/inventory", json={
        "ingredient_name": name,
        "quantity": quantity,
        "unit": unit,
    })


def test_repeat_add_merges_and_sums_quantity(client):
    first = add(client, "chicken breast", 2, "lb")
    second = add(client, "chicken breast", 1.5, "lb")

    assert first.status_code == 201
    assert second.status_code == 200
    assert second.json()["id"] == first.json()["id"]
    assert second.json()["quantity"] == 3.5

    items = client.get("/inventory").json()
    assert len(items) == 1
    assert items[0]["quantity"] == 3.5


def test_different_unit_makes_a_second_row(client):
    add(client, "chicken breast", 2, "lb")
    response = add(client, "chicken breast", 500, "g")

    assert response.status_code == 201
    items = client.get("/inventory").json()
    assert sorted((i["quantity"], i["unit"]) for i in items) == [(2, "lb"), (500, "g")]


@pytest.mark.parametrize(("first_unit", "second_unit"), [("cups", "cup"), ("cup", "cups")])
def test_unit_aliases_merge_into_one_row(client, first_unit, second_unit):
    first = add(client, "rice", 1, first_unit)
    second = add(client, "rice", 2, second_unit)

    assert first.status_code == 201
    assert first.json()["unit"] == "cup"
    assert second.status_code == 200
    assert second.json()["quantity"] == 3
    assert len(client.get("/inventory").json()) == 1


def test_different_ingredients_with_the_same_unit_stay_separate(client):
    add(client, "chicken breast", 2, "lb")
    response = add(client, "ground beef", 1, "lb")

    assert response.status_code == 201
    items = client.get("/inventory").json()
    assert sorted((i["ingredient_name"], i["quantity"]) for i in items) == [("chicken breast", 2), ("ground beef", 1)]


def test_unit_is_normalized_on_create(client):
    assert add(client, "flour", 1, "Pounds").json()["unit"] == "lb"
    assert add(client, "saffron", 1, "pinch").json()["unit"] == "pinch"
    assert add(client, "eggs", 12, "").json()["unit"] == "each"


def test_same_ingredient_in_another_household_does_not_merge(client, other_client):
    add(client, "milk", 1, "l")
    response = add(other_client, "milk", 1, "l")

    assert response.status_code == 201
    assert len(client.get("/inventory").json()) == 1
    assert len(other_client.get("/inventory").json()) == 1


def test_name_that_resolves_to_existing_ingredient_merges(client):
    add(client, "chicken breast", 2, "lb")
    response = add(client, "  Chicken Breast ", 1, "lbs")

    assert response.status_code == 200
    assert response.json()["quantity"] == 3
    assert response.json()["ingredient_name"] == "chicken breast"


def stock(client):
    return client.get("/inventory").json()


def test_patch_changes_quantity_and_unit(client):
    item_id = add(client, "chicken breast", 1, "each").json()["id"]

    response = client.patch(f"/inventory/{item_id}", json={"quantity": 2, "unit": "pounds"})

    assert response.status_code == 200
    assert (response.json()["quantity"], response.json()["unit"]) == (2, "lb")
    # A field left out stays as it was.
    assert client.patch(f"/inventory/{item_id}", json={"quantity": 3}).json()["unit"] == "lb"


def test_patch_to_a_unit_already_in_use_merges(client):
    pounds_id = add(client, "chicken breast", 1, "lb").json()["id"]
    add(client, "chicken breast", 200, "g")
    add(client, "rice", 50, "g")

    response = client.patch(f"/inventory/{pounds_id}", json={"quantity": 100, "unit": "g"})

    assert response.json()["quantity"] == 300
    assert sorted((i["ingredient_name"], i["quantity"], i["unit"]) for i in stock(client)) == [
        ("chicken breast", 300, "g"), ("rice", 50, "g"),
    ]


@pytest.mark.parametrize("quantity", [0, -3])
def test_non_positive_quantities_are_rejected(client, quantity):
    item_id = add(client, "milk", 1, "l").json()["id"]

    assert add(client, "milk", quantity, "l").status_code == 422
    assert client.patch(f"/inventory/{item_id}", json={"quantity": quantity}).status_code == 422
    assert stock(client)[0]["quantity"] == 1


def test_patch_bad_bodies_are_422_and_unknown_id_is_404(client):
    item_id = add(client, "milk", 1, "l").json()["id"]

    assert client.patch(f"/inventory/{item_id}", json={}).status_code == 422
    assert client.patch("/inventory/999", json={"quantity": 2}).status_code == 404


def test_blank_name_is_422(client):
    assert add(client, "  ", 1, "l").status_code == 422
    assert stock(client) == []


def amounts(client):
    return sorted((item["ingredient_name"], item["quantity"], item["unit"]) for item in stock(client))


def test_amount_can_be_left_out(client):
    response = client.post("/inventory", json={"ingredient_name": "rice"})
    assert response.status_code == 201
    assert (response.json()["quantity"], response.json()["unit"]) == (None, None)
    # Saying it again changes nothing, and saying how much replaces "have it".
    assert client.post("/inventory", json={"ingredient_name": "rice"}).status_code == 200
    assert add(client, "rice", 2, "lb").status_code == 200
    assert amounts(client) == [("rice", 2, "lb")]
    # Having it says nothing new about something with an amount.
    assert client.post("/inventory", json={"ingredient_name": "rice"}).json()["quantity"] == 2
    assert amounts(client) == [("rice", 2, "lb")]


def test_amount_can_be_forgotten_and_set_again(client):
    item_id = add(client, "rice", 2, "lb").json()["id"]
    add(client, "rice", 1, "bag")
    add(client, "milk", 1, "l")
    assert client.patch(f"/inventory/{item_id}", json={"quantity": None}).json()["quantity"] is None
    assert amounts(client) == [("milk", 1, "l"), ("rice", None, None)]
    assert client.patch(f"/inventory/{item_id}", json={"quantity": 3, "unit": "cups"}).json()["unit"] == "cup"
