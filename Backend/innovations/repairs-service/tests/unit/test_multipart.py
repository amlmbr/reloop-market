"""Allocation multi-pièces (A5) : dossier à deux références, stock partagé sans double allocation, offre expirée, quantité limitée, budget insuffisant, reproductibilité."""
from datetime import datetime, timedelta, timezone

from app.services.multipart import Dossier, Offer, allocate, evaluate

NOW = datetime(2026, 11, 6, 12, 0, tzinfo=timezone.utc)
FUTURE = NOW + timedelta(days=3)
PAST = NOW - timedelta(days=1)


def offers(**kw):
    return {int(k[1:]): v for k, v in kw.items()}


def test_a_dossier_needing_two_references_counts_only_when_both_are_covered():
    d = Dossier("D1", {1: 1, 2: 1}, 100)
    # budget pour une seule des deux pièces : le dossier N'EST PAS compté, même si une pièce est achetée en théorie
    low = allocate([d], {}, offers(p1=Offer(5000), p2=Offer(6000)), 5500, NOW)
    assert low["chosen"] == [] and low["value"] == 0 and "budget" in low["unfunded"]["D1"]
    ok = allocate([d], {}, offers(p1=Offer(5000), p2=Offer(6000)), 11000, NOW)
    assert ok["chosen"] == ["D1"] and ok["cost_cents"] == 11000 and {p["product_id"] for p in ok["purchases"]} == {1, 2}


def test_stock_already_covering_one_of_the_two_references_reduces_the_purchase_to_the_missing_one():
    r = allocate([Dossier("D1", {1: 1, 2: 1}, 100)], {1: 1}, offers(p2=Offer(6000)), 6000, NOW)
    assert r["chosen"] == ["D1"] and r["cost_cents"] == 6000 and r["purchases"] == [{"product_id": 2, "quantity": 1, "unit_cost_cents": 6000}]
    assert r["allocation"]["D1"][1] == {"from_stock": 1, "to_buy": 0}


def test_shared_stock_is_never_allocated_twice():
    ds = [Dossier("A", {1: 1}, 100), Dossier("B", {1: 1}, 100)]
    r = allocate(ds, {1: 1}, offers(p1=Offer(1000)), 1000, NOW)            # 1 unité en stock + budget pour 1 achat => les deux dossiers sont servis
    assert r["chosen"] == ["A", "B"] and r["cost_cents"] == 1000
    assert sum(v[1]["from_stock"] for v in r["allocation"].values()) == 1      # l'unique unité en stock n'alimente QU'UN dossier
    assert sum(v[1]["to_buy"] for v in r["allocation"].values()) == 1
    r0 = allocate(ds, {1: 1}, offers(p1=Offer(1000)), 0, NOW)              # sans budget : une seule unité => un seul dossier
    assert len(r0["chosen"]) == 1 and r0["cost_cents"] == 0


def test_expired_or_missing_offers_make_a_dossier_unfundable_with_the_reason():
    r = allocate([Dossier("E", {1: 1}, 100), Dossier("F", {2: 1}, 100)], {}, offers(p1=Offer(1000, expires_at=PAST)), 99999, NOW)
    assert r["chosen"] == [] and "expirée" in r["unfunded"]["E"] and "aucune offre" in r["unfunded"]["F"]
    assert allocate([Dossier("E", {1: 1}, 100)], {}, offers(p1=Offer(1000, expires_at=FUTURE)), 1000, NOW)["chosen"] == ["E"]


def test_limited_offer_quantity_blocks_the_dossiers_that_need_more_than_available():
    ds = [Dossier("A", {1: 1}, 100), Dossier("B", {1: 1}, 100), Dossier("C", {1: 1}, 100)]
    r = allocate(ds, {}, offers(p1=Offer(1000, max_qty=2)), 99999, NOW)
    assert len(r["chosen"]) == 2 and r["purchases"][0]["quantity"] == 2 and len(r["unfunded"]) == 1


def test_exact_search_beats_the_greedy_baseline_when_the_most_valuable_dossier_is_a_poor_buy():
    ds = [Dossier("BIG", {1: 1}, 110), Dossier("S1", {2: 1}, 60), Dossier("S2", {3: 1}, 60)]
    of = offers(p1=Offer(10000), p2=Offer(5000), p3=Offer(5000))
    r = allocate(ds, {}, of, 10000, NOW)
    assert r["chosen"] == ["S1", "S2"] and r["value"] == 120 and r["baseline_greedy_value"] == 110 and r["method"] == "exact"


def test_result_is_reproducible_and_independent_of_input_order():
    ds = [Dossier(f"D{i}", {1 + i % 3: 1, 4: 1}, 50 + i) for i in range(8)]
    of = offers(p1=Offer(2000), p2=Offer(3000), p3=Offer(2500), p4=Offer(1500))
    a = allocate(ds, {4: 2}, of, 20000, NOW)
    b = allocate(list(reversed(ds)), {4: 2}, of, 20000, NOW)
    assert a == b and a["cost_cents"] <= 20000


def test_total_cost_never_exceeds_the_budget_over_many_random_cases():
    import random
    rnd = random.Random(3)
    for _ in range(60):
        ds = [Dossier(f"D{i}", {rnd.randint(1, 4): rnd.randint(1, 2), rnd.randint(1, 4): 1}, rnd.randint(10, 200)) for i in range(rnd.randint(1, 9))]
        of = {pid: Offer(rnd.randint(500, 5000), rnd.choice([None, 1, 3]), rnd.choice([None, FUTURE, PAST])) for pid in range(1, 5) if rnd.random() < 0.9}
        stock = {pid: rnd.randint(0, 2) for pid in range(1, 5)}
        budget = rnd.randint(0, 15000)
        r = allocate(ds, stock, of, budget, NOW)
        assert r["cost_cents"] <= budget
        ok, cost, _, why = evaluate([d for d in ds if d.id in r["chosen"]], stock, of, NOW)
        assert ok, why
        used: dict[int, int] = {}
        for per in r["allocation"].values():
            for pid, a in per.items():
                used[pid] = used.get(pid, 0) + a["from_stock"]
        assert all(used[p] <= stock.get(p, 0) for p in used)               # jamais plus d'unités attribuées que le stock
