"""Règle « panier abandonné » : bornes exactes (30 minutes pile), panier vidé, commande ensuite, horizon, clés et texte."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import cart_abandonment as C  # noqa: E402

NOW = 1_800_000_000
IDLE = C.IDLE_MINUTES * 60


def cart(age: int, items: int = 2, order_after: int | None = None, order_at: int | None = None) -> C.Cart:
    at = NOW - age
    return C.Cart("c-test", at, items, order_at if order_at is not None else (at + order_after if order_after is not None else None))


def test_a_cart_is_abandoned_after_exactly_thirty_minutes_not_before():
    assert C.is_abandoned(cart(IDLE - 1), NOW) is False
    assert C.is_abandoned(cart(IDLE), NOW) is True
    assert C.is_abandoned(cart(IDLE + 1), NOW) is True


def test_an_emptied_cart_is_not_abandoned():
    assert C.is_abandoned(cart(IDLE * 2, items=0), NOW) is False


def test_an_order_placed_after_or_at_the_last_cart_update_closes_it():
    assert C.is_abandoned(cart(IDLE * 2, order_after=60), NOW) is False
    assert C.is_abandoned(cart(IDLE * 2, order_after=0), NOW) is False        # commande à la même seconde : le panier est transformé
    assert C.is_abandoned(cart(IDLE * 2, order_after=-60), NOW) is True       # commande AVANT le dernier ajout : le nouveau panier est resté ouvert


def test_an_old_cart_beyond_the_horizon_is_no_longer_reported():
    assert C.is_abandoned(cart(C.HORIZON_HOURS * 3600), NOW) is True
    assert C.is_abandoned(cart(C.HORIZON_HOURS * 3600 + 1), NOW) is False


def test_the_key_identifies_the_cart_so_a_second_abandonment_is_a_new_incident():
    a, b = cart(IDLE * 2), cart(IDLE * 3)
    assert C.alert_key(a) != C.alert_key(b) and C.alert_key(a) == C.alert_key(cart(IDLE * 2))
    assert C.alert_key(a).startswith("CART_ABANDONED:c-test:")


def test_decide_keeps_only_abandoned_carts_and_the_event_time_is_the_moment_it_became_abandoned():
    carts = [C.Cart("a", NOW - IDLE - 5, 1), C.Cart("b", NOW - 60, 3), C.Cart("c", NOW - IDLE - 5, 0), C.Cart("d", NOW - IDLE - 5, 2, NOW - 10)]
    found = C.decide(carts, NOW)
    assert [c.customer_code for c in found.values()] == ["a"]
    assert C.raised_at(carts[0]) == carts[0].cart_at + IDLE


def test_the_message_counts_lines_without_naming_the_customer():
    assert "1 ligne laissée" in C.message(C.Cart("x", 0, 1)) and "3 lignes laissées" in C.message(C.Cart("x", 0, 3))
    assert "secret-pseudo" not in C.message(C.Cart("secret-pseudo", 0, 2))
