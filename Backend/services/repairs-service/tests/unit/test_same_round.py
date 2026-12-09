"""Relancer une recherche qui donne le même résultat n'écrit rien ; tout changement réel ouvre un nouveau tour."""
from types import SimpleNamespace

from app.services.repair_service import same_round

REPORT = {"considered_products": 1, "wanted_model": "M", "excluded": []}
CURRENT = {"status": "MATCHED", "match_report": REPORT}


def row(unit="u1", status="PROPOSED", rank=1, price=100):
    return {"unit_id": unit, "price_cents": price, "grade": "A", "match_type": "EXACT", "rank": rank, "status": status}


def found(unit="u1", price=100):
    return SimpleNamespace(unit_id=unit, price_cents=price, grade="A", match_type="EXACT")


def test_identical_result_is_the_same_round_even_with_old_superseded_rows():
    assert same_round(CURRENT, [row(status="SUPERSEDED", unit="old"), row()], "MATCHED", REPORT, [found()])


def test_any_real_change_is_a_new_round():
    assert not same_round(CURRENT, [row()], "MATCHED", REPORT, [found("u2")])                       # autre exemplaire
    assert not same_round(CURRENT, [row()], "MATCHED", REPORT, [found(price=90)])                   # prix changé
    assert not same_round(CURRENT, [row(status="REJECTED")], "MATCHED", REPORT, [found()])          # un refus : la recherche repropose
    assert not same_round(CURRENT, [row()], "NO_MATCH", REPORT, [])
    assert not same_round({**CURRENT, "status": "SUBMITTED"}, [], "NO_MATCH", REPORT, [])           # première recherche
