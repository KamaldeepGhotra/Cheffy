import pytest

from app import kitchens
from app.models import Household, Profile


def test_first_visit_creates_one_profile_and_kitchen(client_for, db_session):
    client = client_for("kam", user_metadata={"full_name": "Kam"})
    first = client.get("/me")
    assert first.status_code == 200
    body = first.json()
    code = body["kitchen"]["invite_code"]
    assert body == {
        "id": "kam",
        "display_name": "Kam",
        "is_demo": False,
        "kitchen": {
            "id": body["kitchen"]["id"],
            "name": "Kam's kitchen",
            "invite_code": code,
            "members": [{"id": "kam", "display_name": "Kam"}],
            "has_items": False,
        },
    }
    assert client.get("/me").json() == body
    assert (db_session.query(Profile).count(), db_session.query(Household).count()) == (1, 1)


@pytest.mark.parametrize(("claims", "name"), [
    ({"email": "sam.b@example.com"}, "sam.b"),
    ({"email": None}, "Cook"),
    ({"user_metadata": {"full_name": "   "}, "email": None}, "Cook"),
    # People can edit their own metadata at Supabase, so it can hold anything.
    ({"user_metadata": {"full_name": {"a": 1}}, "email": "sam@example.com"}, "sam"),
    ({"user_metadata": {"full_name": "x" * 200}}, "x" * 50),
])
def test_display_name_fallbacks(client_for, claims, name):
    body = client_for("someone", **claims).get("/me").json()
    assert body["display_name"] == name
    assert len(body["kitchen"]["name"]) <= 50


def test_rename_yourself_and_your_kitchen(client_for):
    client = client_for("kam")
    assert client.patch("/me", json={"display_name": "  Kamal "}).json()["display_name"] == "Kamal"
    assert client.patch("/households", json={"name": " Flat 3 "}).json()["kitchen"]["name"] == "Flat 3"
    for bad in ("", "   ", "x" * 51):
        assert client.patch("/me", json={"display_name": bad}).status_code == 422
        assert client.patch("/households", json={"name": bad}).status_code == 422
    body = client.get("/me").json()
    assert (body["display_name"], body["kitchen"]["name"]) == ("Kamal", "Flat 3")


def test_invite_codes_use_the_clear_alphabet_and_never_repeat(db_session, monkeypatch):
    code = kitchens.new_invite_code()
    assert len(code) == 6
    assert set(code) <= set("ABCDEFGHJKMNPQRSTUVWXYZ23456789")

    codes = iter(["AAAAAA", "AAAAAA", "BBBBBB"])
    monkeypatch.setattr(kitchens, "new_invite_code", lambda: next(codes))
    assert kitchens.create_household(db_session, "One").invite_code == "AAAAAA"
    assert kitchens.create_household(db_session, "Two").invite_code == "BBBBBB"
