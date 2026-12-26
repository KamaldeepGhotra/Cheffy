import pytest

from app.matching import canonical, is_staple, related, satisfies


@pytest.mark.parametrize(
    ("stock", "needed"),
    [
        ("chicken", "chicken breast"),
        ("chicken breast", "chicken"),
        ("cilantro", "fresh coriander leaves"),
        ("scallions", "green onion"),
        ("spring onions", "scallion"),
        ("onion", "red onion"),
        ("basmati rice", "rice"),
        ("boneless skinless chicken breasts", "chicken breast"),
        ("minced beef", "ground beef"),
        ("beef mince", "lean ground beef"),
        ("parmesan", "grated Parmesan cheese"),
        ("extra virgin olive oil", "olive oil"),
        ("prawns", "shrimp"),
        ("lemon", "lemon juice"),
        ("spaghetti", "pasta"),
        ("red capsicum", "red bell pepper"),
        ("whole milk", "milk"),
        ("eggs", "egg yolks"),
        ("chicken stock", "chicken broth"),
        ("black pepper", "freshly-ground black pepper"),
        ("parmesan", "freshly-grated parmesan"),
        ("peaches", "peach"),
        ("cumin powder", "ground cumin"),
    ],
)
def test_covers(stock, needed):
    assert satisfies(stock, needed)


@pytest.mark.parametrize(
    ("stock", "needed"),
    [
        ("chicken", "chicken stock"),
        ("tomato", "tomato sauce"),
        ("tomato", "canned tomatoes"),
        ("onion", "green onion"),
        ("potato", "sweet potato"),
        ("butter", "peanut butter"),
        ("milk", "coconut milk"),
        ("black pepper", "bell pepper"),
        ("chicken thigh", "chicken breast"),
        ("spaghetti", "penne"),
        ("lemon juice", "lemon"),
        ("cream", "cream cheese"),
        ("ground beef", "beef"),
        ("ground beef", "ground beet"),
        ("rice", "rice vinegar"),
        ("cilantro", "ground coriander"),
        ("", "rice"),
    ],
)
def test_does_not_cover(stock, needed):
    assert not satisfies(stock, needed)


@pytest.mark.parametrize("name", [
    "salt", "Kosher salt", "freshly ground black pepper", "water", "warm water", "extra-virgin olive oil",
    "all-purpose flour", "ground cumin", "dried oregano", "smoked paprika", "bay leaves", "granulated sugar",
])
def test_staples(name):
    assert is_staple(name)


@pytest.mark.parametrize("name", ["fresh basil", "garlic", "onion", "bell pepper", "butter", "cilantro", "rice"])
def test_not_staples(name):
    assert not is_staple(name)


def test_related_names_another_cut():
    assert related(["chicken thigh", "rice"], "chicken breast") == ["chicken thigh"]
    assert related(["rice"], "chicken breast") == []


def test_canonical_survives_odd_input():
    assert canonical("") == ""
    assert canonical("fresh") == "fresh"


@pytest.mark.parametrize(("written", "name"), [
    ("a little butter", "butter"),
    ("tblsp butter", "butter"),
    ("soft butter", "butter"),
    ("spoons of lemon juice", "lemon juice"),
    ("squeeze of lemon juice", "lemon juice"),
    ("stalk of celery", "celery"),
    ("and chicken breast", "chicken breast"),
    ("chicken broth.", "chicken broth"),
    ("any kind of chicken", "chicken"),
    ("cheese of your choice", "cheese"),
    ("pasta noodles of choice", "pasta"),
    ("fettuccini pasta", "fettuccine"),
    ("fettuccine egg noodles", "fettuccine"),
    ("farfalle pasta", "farfalle"),
    ("parmesan reggiano cheese", "parmesan"),
    ("parmiggiano-reggiano cheese", "parmesan"),
    ("broccoli florets", "broccoli"),
    ("cauliflower florets", "cauliflower"),
    ("celery with leaves", "celery"),
    ("thyme leaves", "thyme"),
    ("dried oregano leaves", "dried oregano"),
    ("extra-sharp cheddar", "cheddar"),
    ("very ripe bananas", "banana"),
    ("crushed red pepper", "red pepper flake"),
    ("dried crushed red pepper flakes", "dried red pepper flake"),
    ("powdered garlic", "garlic powder"),
])
def test_one_name_for_each_way_of_writing_it(written, name):
    assert canonical(written) == name


@pytest.mark.parametrize("name", [
    "bay leaf", "egg noodle", "rice noodle", "soft tofu", "cream of tartar", "leg of lamb", "whole milk", "lettuce leaf",
    "red pepper flake", "red bell pepper", "goat cheese", "clove", "light cream", "roasted red bell pepper", "part-skim ricotta",
])
def test_names_that_stay_as_they_are(name):
    assert canonical(name) == name
