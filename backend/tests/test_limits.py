import pytest
from fastapi import HTTPException

from app import limits


@pytest.fixture()
def clock(monkeypatch):
    now = [1000.0]
    monkeypatch.setattr(limits, "now", lambda: now[0])
    return now


def refused(*uses):
    with pytest.raises(HTTPException) as error:
        limits.spend(list(uses), "Slow down")
    assert (error.value.status_code, error.value.detail) == (429, "Slow down")
    return True


def test_allows_up_to_the_limit_then_again_after_an_hour(clock):
    for _ in range(20):
        limits.spend([("kam", 20)], "Slow down")
    assert refused(("kam", 20))
    limits.spend([("sam", 20)], "Slow down")
    clock[0] += 3599
    assert refused(("kam", 20))
    clock[0] += 1
    limits.spend([("kam", 20)], "Slow down")


def test_a_refusal_counts_nothing(clock):
    limits.spend([("all", 1)], "Slow down")
    for _ in range(3):
        assert refused(("kam", 1), ("all", 1))
    limits.spend([("kam", 1)], "Slow down")


def test_old_keys_are_forgotten(clock):
    for number in range(50):
        limits.spend([(f"person-{number}", 5)], "Slow down")
    clock[0] += 3600
    limits.spend([("kam", 5)], "Slow down")
    assert list(limits._uses) == ["kam"]
