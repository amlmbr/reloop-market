"""Rapprochement des deux familles de rapports sur UN MÊME jeu FICTIF : le chiffre financier (paiements − remboursements, par date de paiement) et le chiffre opérationnel de l'assistant
(commandes créées dans la période aux statuts payés) ne sont PAS censés être égaux ; chaque écart a une cause nommée. Aucune égalité n'est forcée.

Semaine W : lundi 2026-12-07 → dimanche 2026-12-13 (Europe/Paris). Calcul fait le 2026-12-15.
  O1  créée dim. 12-06 23:30 (semaine précédente), payée lun. 12-07 00:10, 100,00 €
  O2  créée mer. 12-09, payée le jour même, 50,00 €
  O3  créée jeu. 12-10, paiement REFUSÉ, 80,00 €
  O4  créée ven. 12-11, payée, remboursée sam. 12-12 (60,00 €), commande ANNULÉE, 60,00 €
  O5  créée dim. 12-13 22:00, payée lun. 12-14 00:05 (semaine suivante), 40,00 €
"""
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "dags"))
sys.path.insert(0, str(HERE.parents[2] / "services" / "assistant-service"))
from reloop_reporting import definitions  # noqa: E402
from app.services import reporting  # noqa: E402

DAYS = ["2026-12-07", "2026-12-08", "2026-12-09", "2026-12-10", "2026-12-11", "2026-12-12", "2026-12-13"]


def financial() -> dict:
    metrics = {
        "by_provider": [{"currency": "EUR", "provider": "simulated", "gross_cents": 21000, "gross_count": 3, "refund_cents": 6000, "refund_count": 1}],
        "by_day": [{"day": "2026-12-07", "currency": "EUR", "gross_cents": 10000, "refund_cents": 0, "paid_orders": 1},
                   {"day": "2026-12-09", "currency": "EUR", "gross_cents": 5000, "refund_cents": 0, "paid_orders": 1},
                   {"day": "2026-12-11", "currency": "EUR", "gross_cents": 6000, "refund_cents": 0, "paid_orders": 1},
                   {"day": "2026-12-12", "currency": "EUR", "gross_cents": 0, "refund_cents": 6000, "paid_orders": 0}],
        "sales": [{"currency": "EUR", "sales_cents": 15000}],                 # O2 + O4 + O5 : créées dans W et payées à la date du calcul
        "paid_orders": [{"currency": "EUR", "n": 3}], "created_orders": [{"currency": "EUR", "n": 4}], "declined": [{"currency": "EUR", "n": 1}],
        "quality": {"duplicate_payments": 0, "duplicate_refunds": 0, "late_events": 0, "quarantined_events": 0, "synthetic_excluded": 0, "orphan_payments": 0, "amount_mismatch": 0,
                    "refunds_without_payment": 0, "over_refunded_orders": 0, "matching": {"payments": {"correlation": 3, "date_rule": 0, "none": 0}, "refunds": {"payment_id": 1, "date_rule": 0, "none": 0}}},
        "pilotage": {"repairs": {}, "low_stock_raised_in_week": 0, "snapshot": {"active_low_stock": 0, "critical_low_stock": 0}, "deliveries": {"available": False, "reason": "non publié"}},
    }
    return definitions.assemble("2026-W50", DAYS, metrics, None)


def operational() -> dict:
    created_in_w = [{"status": "DELIVERED", "total_cents": 5000},          # O2
                    {"status": "PAYMENT_FAILED", "total_cents": 8000},     # O3
                    {"status": "CANCELLED", "total_cents": 6000},          # O4 (annulée : plus comptée)
                    {"status": "PAID", "total_cents": 4000}]               # O5 (payée le 12-14, avant le calcul du 12-15)
    return reporting.orders_section(created_in_w, False)


def test_the_financial_figures_follow_payment_dates_and_refunds():
    a = financial()
    assert (a["gross_paid_cents"], a["refunds_cents"], a["net_cash_cents"]) == (21000, 6000, 15000)
    assert a["paid_orders"] == 3 and a["created_orders"] == 4 and a["declined_attempts"] == 1
    assert a["sales_cents"] == 15000


def test_the_operational_figure_counts_paid_orders_created_in_the_period_without_subtracting_refunds():
    b = operational()
    assert b["revenue_eur"] == 90.0 and b["paid_orders"] == 2 and b["average_basket_eur"] == 45.0 and b["payments_declined"] == 1


def test_every_gap_between_the_two_has_a_named_cause_and_no_equality_is_forced():
    a, b = financial(), operational()
    ops_cents = round(b["revenue_eur"] * 100)
    assert a["net_cash_cents"] != ops_cents and a["gross_paid_cents"] != ops_cents
    o1_paid_in_w_created_before = 10000          # payée dans W, créée avant W : dans le brut financier, hors période pour l'assistant
    o5_created_in_w_paid_after = 4000            # créée dans W, payée après W : dans l'assistant, pas dans les encaissements de W
    o4_cancelled_after_refund = 6000             # remboursée : brut financier +6000 puis remboursement −6000 ; annulée donc hors assistant
    assert a["net_cash_cents"] == ops_cents + o1_paid_in_w_created_before - o5_created_in_w_paid_after
    assert a["gross_paid_cents"] == ops_cents + o1_paid_in_w_created_before - o5_created_in_w_paid_after + o4_cancelled_after_refund
    assert a["sales_cents"] == ops_cents + o4_cancelled_after_refund, "les ventes financières comptent O4 (créée et payée dans W) que l'assistant exclut parce qu'elle est annulée"
