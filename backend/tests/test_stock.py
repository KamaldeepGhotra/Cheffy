import pytest

from app.models import Ingredient, InventoryItem
from app.stock import Need, allocate


def row(name, quantity, unit):
    return InventoryItem(ingredient=Ingredient(name=name), quantity=quantity, unit=unit)


def test_exact_matches_are_served_before_family_matches():
    breast = row("chicken breast", 500, "g")
    # "chicken" comes first, but the recipe that names the cut has the better claim to it.
    chicken, exact = allocate([breast], [Need("chicken", 400, "g"), Need("chicken breast", 400, "g")])

    assert exact.taken == [(breast, 400)]
    assert exact.short == 0
    assert chicken.taken == [(breast, 100)]
    assert chicken.short == pytest.approx(300)
    assert breast.quantity == 500


def test_need_without_an_amount_takes_nothing_but_sees_the_stock():
    parsley = row("parsley", 1, "bunch")
    [found] = allocate([parsley], [Need("fresh parsley", None, None)])
    [absent] = allocate([], [Need("fresh parsley", None, None)])

    assert (found.taken, found.short, found.unconvertible) == ([], 0, [parsley])
    assert (absent.taken, absent.short, absent.unconvertible) == ([], 0, [])


def test_shortfall_is_in_the_needed_unit():
    [got] = allocate([row("rice", 8, "oz")], [Need("rice", 1, "lb")])
    assert got.short == pytest.approx(0.5)


def test_stock_in_another_kind_of_unit_is_reported():
    lemon = row("lemon", 2, "each")
    [juice] = allocate([lemon], [Need("lemon juice", 2, "tbsp")])
    assert (juice.taken, juice.short, juice.unconvertible) == ([], 2, [lemon])


def test_promised_stock_is_not_offered_again():
    rice = row("rice", 3, "cup")
    left = {}
    allocate([rice], [Need("rice", 2, "cup")], left)
    [later] = allocate([rice], [Need("rice", 2, "cup")], left)
    assert later.short == pytest.approx(1)
