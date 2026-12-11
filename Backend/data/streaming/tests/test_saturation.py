"""Règle de saturation d'entrepôt : bornes exactes (90 % exactement, juste au-dessus), sévérité, texte. Mêmes bornes que la vue `warehouse_occupancy` du stock-service."""
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import saturation as S  # noqa: E402


def test_exactly_ninety_percent_is_not_a_saturation_and_one_unit_more_is():
    assert S.is_saturated(900, 1000) is False
    assert S.is_saturated(901, 1000) is True


def test_the_decision_uses_integers_so_rounding_can_never_move_the_threshold():
    assert S.is_saturated(527, 586) is False          # 89,93 %
    assert S.is_saturated(528, 586) is True           # 90,10 %
    assert S.is_saturated(9, 10) is False             # 90 % pile
    assert S.is_saturated(10, 10) is True
    assert S.fill_percent(900, 1000) == "90,0" and S.fill_percent(901, 1000) == "90,1"
    assert S.fill_percent(527, 586) == "89,9" and S.fill_percent(528, 586) == "90,1"


def test_severity_is_critical_only_when_the_warehouse_is_full():
    assert S.severity(901, 1000) == "WARNING"
    assert S.severity(999, 1000) == "WARNING"
    assert S.severity(1000, 1000) == "CRITICAL"
    assert S.severity(1010, 1000) == "CRITICAL"


def test_key_and_message_identify_the_warehouse_and_the_threshold():
    assert S.alert_key(2) == "WAREHOUSE_SATURATION:2"
    assert S.message(2, 548, 586) == "Entrepôt 2 : 548 unité(s) pour une capacité de 586 (93,5 % ; alerte au-dessus de 90 %)."


@pytest.mark.parametrize("used,capacity", [(1, 0), (1, -5), (-1, 10)])
def test_inconsistent_inputs_are_refused_not_guessed(used, capacity):
    with pytest.raises(ValueError):
        S.is_saturated(used, capacity)


def test_the_rule_agrees_with_the_stock_service_view_on_the_real_warehouses():
    """La vue SQL du stock-service : used * 100 > capacity * 90. Mêmes entiers, même résultat sur les trois entrepôts réels (1152, 586 et 2082 unités)."""
    for used, capacity in ((714, 1152), (547, 586), (791, 2082), (1037, 1152), (1036, 1152)):
        assert S.is_saturated(used, capacity) == (used * 100 > capacity * 90)
