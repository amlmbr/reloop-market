"""Livraison complète (pile réelle) : préparation, affectation des livreurs, mission du livreur, incidents et retours, droits par rôle, quantités, rejeu (ADR-031).
Les livreurs de démonstration sont ceux de la graine (profils synthétiques 1 à 4) : 1 = courier.a (zones : toutes celles du jeu), 2 = courier.b. Les profils créés par un test portent le préfixe TST-COURIER- (purgés en fin d'exécution)."""
import sys
import uuid
from pathlib import Path

import httpx
import pytest

from conftest import ORDERS, auth
from test_delivery import cancel, paid_order, payment_of, transition, wait_cancelled
from test_orders_service import get_order, make_product, order  # noqa: F401  (make_product est une fixture)
from test_stock_service import stock_of

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from burst import burst  # noqa: E402

COURIER_A, COURIER_B = 1, 2


def call(method, path, token, **kw):
    return httpx.request(method, f"{ORDERS}{path}", headers=auth(token), timeout=60, **kw)


def act(tokens, who, did, action, body=None, key=None):
    headers = {**auth(tokens[who])}
    if key:
        headers["Idempotency-Key"] = key
    return httpx.post(f"{ORDERS}/v1/deliveries/{did}/{action}", json=body if body is not None else {}, headers=headers, timeout=60)


def delivery_id(tokens, oid):
    items = call("GET", "/v1/deliveries", tokens["logistics"], params={"q": str(oid)}).json()["items"]
    mine = [d for d in items if d["order_id"] == oid]
    assert len(mine) == 1, items
    return mine[0]["id"]


def detail(tokens, did, who="logistics"):
    r = call("GET", f"/v1/deliveries/{did}", tokens[who])
    assert r.status_code == 200, r.text
    return r.json()


def event_types(tokens, did):
    return [e["type"] for e in detail(tokens, did)["events"]]


def ready_delivery(tokens, make_product, quantity=2, stock=5):
    pid, oid = paid_order(tokens, make_product, quantity=quantity, stock=stock)
    transition(tokens, oid, "PREPARING")
    did = delivery_id(tokens, oid)
    r = act(tokens, "logistics", did, "ready")
    assert r.status_code == 200 and r.json()["delivery"]["status"] == "READY", r.text
    return pid, oid, did


def assigned_delivery(tokens, make_product, **kw):
    pid, oid, did = ready_delivery(tokens, make_product, **kw)
    r = act(tokens, "logistics", did, "assign", {"courier_id": COURIER_A, "reason": "essai"})
    assert r.status_code == 200 and r.json()["delivery"]["status"] == "ASSIGNED", r.text
    return pid, oid, did


def in_delivery(tokens, make_product, **kw):
    pid, oid, did = assigned_delivery(tokens, make_product, **kw)
    assert act(tokens, "courier", did, "pickup").status_code == 200
    assert act(tokens, "courier", did, "start").json()["delivery"]["status"] == "IN_DELIVERY"
    return pid, oid, did


@pytest.fixture(autouse=True)
def couriers_available(tokens):
    """Les deux livreurs liés déclarent leur disponibilité pour la durée du test, puis la retirent (la graine les laisse indisponibles)."""
    for who in ("courier", "courier_b"):
        assert call("PUT", "/v1/couriers/me/availability", tokens[who], json={"available": True}).status_code == 200
    yield
    for who in ("courier", "courier_b"):
        call("PUT", "/v1/couriers/me/availability", tokens[who], json={"available": False})


def test_a_courier_profile_is_admin_only_and_one_identity_cannot_have_two_profiles(tokens):
    body = {"display_name": "TST-COURIER-" + uuid.uuid4().hex[:8], "zones": ["75", "69"], "capacity": 2, "identity_subject": "test-" + uuid.uuid4().hex}
    assert call("POST", "/v1/couriers", tokens["logistics"], json=body).status_code == 403
    assert call("POST", "/v1/couriers", tokens["customer"], json=body).status_code == 403
    first = call("POST", "/v1/couriers", tokens["admin"], json=body)
    assert first.status_code == 200 and first.json()["identity_linked"] is True and first.json()["zones"] == ["75", "69"], first.text
    again = call("POST", "/v1/couriers", tokens["admin"], json={**body, "display_name": "TST-COURIER-" + uuid.uuid4().hex[:8]})
    assert again.status_code == 409 and again.json()["code"] == "COURIER_IDENTITY_TAKEN", again.text
    assert call("POST", "/v1/couriers", tokens["admin"], json={**body, "zones": ["7"], "identity_subject": None}).status_code == 422
    listed = call("GET", "/v1/couriers", tokens["analyst"]).json()
    assert "identity_subject" not in listed[0] and any(c["id"] == COURIER_A for c in listed)


def test_the_whole_delivery_flow_moves_the_order_and_consumes_the_stock_once(tokens, make_product, su):
    pid, oid, did = ready_delivery(tokens, make_product, quantity=2, stock=5)
    assigned = act(tokens, "logistics", did, "assign", {"courier_id": COURIER_A})
    assert assigned.status_code == 200 and assigned.json()["delivery"]["courier_id"] == COURIER_A
    assert get_order(tokens["customer"], oid).json()["status"] == "PREPARING"
    assert act(tokens, "courier", did, "pickup").json()["delivery"]["status"] == "PICKED_UP"
    assert get_order(tokens["customer"], oid).json()["status"] == "SHIPPED"
    after_pickup = stock_of(tokens["analyst"], pid)
    assert (after_pickup["quantity_on_hand"], after_pickup["quantity_reserved"]) == (3, 0), "stock consommé à la prise en charge"
    assert act(tokens, "courier", did, "start").json()["delivery"]["status"] == "IN_DELIVERY"
    done = act(tokens, "courier", did, "confirm", {"received_by": "Mme Martin", "note": "remis en main propre"})
    assert done.status_code == 200, done.text
    d = done.json()
    assert d["delivery"]["status"] == "DELIVERED" and d["delivered_to"] == "Mme Martin" and d["proof_note"] == "remis en main propre"
    assert all(l["delivered_quantity"] == l["quantity"] for l in d["lines"])
    assert get_order(tokens["customer"], oid).json()["status"] == "DELIVERED"
    assert event_types(tokens, did) == ["READY", "ASSIGNED", "PICKED_UP", "IN_DELIVERY", "DELIVERED"]
    final = stock_of(tokens["analyst"], pid)
    assert (final["quantity_on_hand"], final["quantity_reserved"]) == (3, 0), "pas de second effet sur le stock"
    # chaque action rejouée renvoie l'état atteint, sans nouvel événement ni nouvel effet
    for who, action in (("logistics", "ready"), ("courier", "pickup"), ("courier", "start"), ("courier", "confirm")):
        r = act(tokens, who, did, action)
        assert r.status_code in (200, 409), (action, r.text)
    assert act(tokens, "courier", did, "confirm").json()["delivery"]["status"] == "DELIVERED"
    assert event_types(tokens, did) == ["READY", "ASSIGNED", "PICKED_UP", "IN_DELIVERY", "DELIVERED"]
    assert stock_of(tokens["analyst"], pid)["quantity_on_hand"] == 3


def test_the_server_refuses_transitions_out_of_order(tokens, make_product):
    # une commande payée mais pas encore en préparation ne peut pas être déclarée prête
    pid, oid = paid_order(tokens, make_product)
    did = delivery_id(tokens, oid)
    r = act(tokens, "logistics", did, "ready")
    assert r.status_code == 409 and r.json()["code"] == "ORDER_NOT_PREPARED", r.text
    assert act(tokens, "logistics", did, "assign", {"courier_id": COURIER_A}).status_code == 409          # pas prête
    assert act(tokens, "courier", did, "pickup").status_code == 404                                        # pas à ce livreur
    transition(tokens, oid, "PREPARING")
    assert act(tokens, "logistics", did, "ready").status_code == 200
    assert act(tokens, "logistics", did, "reassign", {"courier_id": COURIER_B, "reason": "x"}).status_code == 409   # rien à réaffecter
    assert act(tokens, "logistics", did, "unassign", {"reason": "x"}).status_code == 200                              # déjà prête : rejeu sans effet
    assert act(tokens, "logistics", did, "assign", {"courier_id": COURIER_A, "reason": "ok"}).status_code == 200
    for action in ("start", "confirm", "incident"):
        body = {"kind": "CUSTOMER_ABSENT"} if action == "incident" else None
        assert act(tokens, "courier", did, action, body).status_code == 409, action                          # avant la prise en charge
    assert act(tokens, "logistics", did, "return", {"reason": "x"}).status_code == 409                       # on ne retourne pas un colis non pris en charge
    assert act(tokens, "logistics", did, "assign", {"courier_id": COURIER_B, "reason": "x"}).status_code == 409   # déjà affectée : réaffecter avec motif
    assert act(tokens, "logistics", did, "reassign", {"courier_id": COURIER_B}).status_code == 422                # motif obligatoire
    assert act(tokens, "logistics", did, "unassign", {}).status_code == 422
    r = act(tokens, "logistics", did, "assign", {"courier_id": 999_999})
    assert r.status_code in (404, 409)


def test_assignment_rules_capacity_availability_and_reassignment_are_traced(tokens, make_product):
    # capacité : un livreur de test à 1 mission
    profile = call("POST", "/v1/couriers", tokens["admin"], json={"display_name": "TST-COURIER-" + uuid.uuid4().hex[:8], "zones": ["75", "69", "59", "13", "31", "33", "35", "44", "67", "06"], "capacity": 1})
    assert profile.status_code == 200, profile.text
    cid = profile.json()["id"]
    _, _, d1 = ready_delivery(tokens, make_product)
    _, _, d2 = ready_delivery(tokens, make_product)
    r = act(tokens, "logistics", d1, "assign", {"courier_id": cid})
    assert r.status_code == 422 and r.json()["code"] == "REASON_REQUIRED", "disponibilité non déclarée : motif obligatoire"
    ok = act(tokens, "logistics", d1, "assign", {"courier_id": cid, "reason": "livreur sans compte, affecté par téléphone"})
    assert ok.status_code == 200
    full = act(tokens, "logistics", d2, "assign", {"courier_id": cid, "reason": "encore"})
    assert full.status_code == 409 and full.json()["code"] == "COURIER_AT_CAPACITY", full.text
    # réaffectation avec motif : tracée avec l'ancien livreur
    re = act(tokens, "logistics", d1, "reassign", {"courier_id": COURIER_B, "reason": "livreur malade"})
    assert re.status_code == 200 and re.json()["delivery"]["courier_id"] == COURIER_B, re.text
    ev = [e for e in re.json()["events"] if e["type"] == "REASSIGNED"]
    assert len(ev) == 1 and ev[0]["reason"] == "livreur malade" and ev[0]["actor_role"] == "logistics"
    assert call("GET", "/v1/couriers", tokens["logistics"]).json() and next(c for c in call("GET", "/v1/couriers", tokens["logistics"]).json() if c["id"] == cid)["load"] == 0
    # désactivation : plus aucune affectation
    assert call("PUT", f"/v1/couriers/{cid}/active", tokens["admin"], json={"available": False}).status_code == 200
    gone = act(tokens, "logistics", d2, "assign", {"courier_id": cid, "reason": "x"})
    assert gone.status_code == 409 and gone.json()["code"] == "COURIER_INACTIVE"
    assert call("PUT", f"/v1/couriers/{cid}/active", tokens["logistics"], json={"available": True}).status_code == 403


def test_roles_a_courier_only_sees_and_changes_their_own_missions(tokens, make_product):
    _, oid, did = assigned_delivery(tokens, make_product)
    mine = call("GET", "/v1/deliveries", tokens["courier"]).json()
    assert any(d["id"] == did for d in mine["items"]) and mine["counters"] == {}, "le livreur ne voit pas les compteurs globaux"
    assert all(d["courier_id"] == COURIER_A for d in mine["items"])
    assert not any(d["id"] == did for d in call("GET", "/v1/deliveries", tokens["courier_b"]).json()["items"])
    assert call("GET", f"/v1/deliveries/{did}", tokens["courier_b"]).status_code == 404
    for action, body in (("pickup", None), ("start", None), ("confirm", None), ("incident", {"kind": "OTHER", "note": "x"})):
        assert act(tokens, "courier_b", did, action, body).status_code == 404, action
    # rôles : client et analyste n'agissent jamais ; la logistique n'agit pas à la place du livreur
    assert call("GET", "/v1/deliveries", tokens["customer"]).status_code == 403
    assert call("GET", f"/v1/deliveries/{did}", tokens["customer"]).status_code == 403
    assert call("GET", f"/v1/deliveries/{did}", tokens["analyst"]).status_code == 200
    for action in ("ready", "assign", "reassign", "unassign", "return"):
        assert act(tokens, "analyst", did, action, {"courier_id": COURIER_B, "reason": "x"}).status_code == 403, action
        assert act(tokens, "customer", did, action, {"courier_id": COURIER_B, "reason": "x"}).status_code == 403, action
    for action in ("pickup", "start", "confirm", "incident"):
        assert act(tokens, "logistics", did, action, {"kind": "OTHER", "note": "x"}).status_code == 403, action
        assert act(tokens, "analyst", did, action, {"kind": "OTHER", "note": "x"}).status_code == 403, action
    assert call("GET", f"/v1/deliveries/{did}/suggestion", tokens["analyst"]).status_code == 403
    # un livreur sans profil rapproché n'a aucun accès aux missions
    assert call("GET", "/v1/couriers/me", tokens["logistics"]).status_code == 403


def test_failed_attempts_retry_then_return_and_no_early_restock(tokens, make_product, su):
    pid, oid, did = in_delivery(tokens, make_product, quantity=2, stock=5)
    stock_in_transit = stock_of(tokens["analyst"], pid)
    assert (stock_in_transit["quantity_on_hand"], stock_in_transit["quantity_reserved"]) == (3, 0)
    assert act(tokens, "courier", did, "incident", {"kind": "OTHER"}).status_code == 422                     # « autre » exige une note
    for n in (1, 2):
        r = act(tokens, "courier", did, "incident", {"kind": "CUSTOMER_ABSENT", "note": f"tentative {n}"})
        assert r.status_code == 200 and r.json()["delivery"]["status"] == "FAILED_ATTEMPT" and r.json()["delivery"]["attempts"] == n, r.text
        tracking = get_order(tokens["customer"], oid).json()["shipment"]
        assert {"code": "FAILED_ATTEMPT"}.items() <= {"code": tracking["events"][-1]["code"]}.items() or any(e["code"] == "FAILED_ATTEMPT" for e in tracking["events"])
        retry = act(tokens, "courier", did, "start")
        assert retry.status_code == 200 and retry.json()["delivery"]["status"] == "IN_DELIVERY"
    third = act(tokens, "courier", did, "incident", {"kind": "REFUSED", "note": "colis refusé"})
    assert third.json()["delivery"]["attempts"] == 3
    blocked = act(tokens, "courier", did, "start")
    assert blocked.status_code == 409 and blocked.json()["code"] == "MAX_ATTEMPTS_REACHED", blocked.text
    # le client voit le type d'incident mais jamais le livreur
    timeline = get_order(tokens["customer"], oid).json()["shipment"]["events"]
    failed = [e for e in timeline if e["code"] == "FAILED_ATTEMPT"]
    assert len(failed) == 3 and {e["detail"] for e in failed} == {"CUSTOMER_ABSENT", "REFUSED"}
    assert "Camille" not in str(timeline) and "courier" not in str(timeline).lower()
    # retour : motif obligatoire ; la réception ne remet RIEN en stock automatiquement
    assert act(tokens, "logistics", did, "return", {}).status_code == 422
    assert act(tokens, "logistics", did, "return", {"reason": "3 échecs"}).json()["delivery"]["status"] == "RETURNING"
    assert get_order(tokens["customer"], oid).json()["status"] == "SHIPPED", "colis en transport : la commande n'est pas encore retournée"
    assert stock_of(tokens["analyst"], pid)["quantity_on_hand"] == 3, "colis encore en transport : aucune remise en stock"
    assert act(tokens, "logistics", did, "return/receive", {"qc": "FINE"}).status_code == 422
    received = act(tokens, "logistics", did, "return/receive", {"qc": "OK", "note": "colis intact"})
    assert received.status_code == 200 and received.json()["delivery"]["status"] == "RETURNED" and received.json()["return_qc"] == "OK", received.text
    assert get_order(tokens["customer"], oid).json()["status"] == "RETURNED"
    assert stock_of(tokens["analyst"], pid)["quantity_on_hand"] == 3, "la remise en stock passe par la réception de stock habituelle, jamais automatiquement"
    assert event_types(tokens, did).count("RETURNED") == 1
    assert act(tokens, "logistics", did, "return/receive", {"qc": "OK"}).json()["delivery"]["status"] == "RETURNED"      # rejeu
    assert event_types(tokens, did).count("RETURNED") == 1


def test_quantities_never_exceed_the_order_and_a_partial_delivery_is_refused(tokens, make_product):
    pid, oid, did = in_delivery(tokens, make_product, quantity=3, stock=5)
    line = detail(tokens, did)["lines"][0]
    assert line["quantity"] == 3 and line["delivered_quantity"] == 0
    over = act(tokens, "courier", did, "confirm", {"lines": [{"order_item_id": line["order_item_id"], "delivered_quantity": 4}]})
    assert over.status_code == 422 and over.json()["code"] == "QUANTITY_EXCEEDS_ORDERED", over.text
    partial = act(tokens, "courier", did, "confirm", {"lines": [{"order_item_id": line["order_item_id"], "delivered_quantity": 2}]})
    assert partial.status_code == 422 and partial.json()["code"] == "PARTIAL_DELIVERY", partial.text
    unknown = act(tokens, "courier", did, "confirm", {"lines": [{"order_item_id": 999_999_999, "delivered_quantity": 1}]})
    assert unknown.status_code == 422
    assert detail(tokens, did)["delivery"]["status"] == "IN_DELIVERY" and detail(tokens, did)["lines"][0]["delivered_quantity"] == 0
    ok = act(tokens, "courier", did, "confirm", {"lines": [{"order_item_id": line["order_item_id"], "delivered_quantity": 3}]})
    assert ok.status_code == 200 and ok.json()["lines"][0]["delivered_quantity"] == 3


def test_cancelling_before_the_pickup_frees_the_courier_and_after_it_is_refused(tokens, make_product):
    pid, oid, did = assigned_delivery(tokens, make_product, quantity=2, stock=5)
    load_before = next(c for c in call("GET", "/v1/couriers", tokens["logistics"]).json() if c["id"] == COURIER_A)["load"]
    assert load_before >= 1
    assert cancel(tokens["customer"], oid, "CHANGED_MIND").status_code == 200
    wait_cancelled(tokens, oid)
    d = detail(tokens, did)
    assert d["delivery"]["status"] == "CANCELLED" and payment_of(tokens, oid)["status"] == "REFUNDED"
    assert (stock_of(tokens["analyst"], pid)["quantity_on_hand"], stock_of(tokens["analyst"], pid)["quantity_reserved"]) == (5, 0)
    assert next(c for c in call("GET", "/v1/couriers", tokens["logistics"]).json() if c["id"] == COURIER_A)["load"] == load_before - 1
    assert "CANCELLED" in [e["type"] for e in d["events"]]
    assert act(tokens, "courier", did, "pickup").status_code == 409, "une livraison annulée ne se prend plus en charge"
    # après la prise en charge : plus d'annulation
    _, oid2, did2 = assigned_delivery(tokens, make_product)
    assert act(tokens, "courier", did2, "pickup").status_code == 200
    refused = cancel(tokens["customer"], oid2, "CHANGED_MIND")
    assert refused.status_code == 409 and "pris le colis" in refused.json()["detail"], refused.text


def test_an_idempotency_key_replays_an_action_without_a_second_event(tokens, make_product):
    pid, oid = paid_order(tokens, make_product)
    transition(tokens, oid, "PREPARING")
    did = delivery_id(tokens, oid)
    key = "ready-" + uuid.uuid4().hex
    assert act(tokens, "logistics", did, "ready", key=key).status_code == 200
    assert act(tokens, "logistics", did, "ready", key=key).status_code == 200
    assert event_types(tokens, did) == ["READY"]
    k2 = "assign-" + uuid.uuid4().hex
    assert act(tokens, "logistics", did, "assign", {"courier_id": COURIER_A}, key=k2).status_code == 200
    assert act(tokens, "logistics", did, "assign", {"courier_id": COURIER_A}, key=k2).status_code == 200
    assert event_types(tokens, did) == ["READY", "ASSIGNED"]
    assert act(tokens, "logistics", did, "assign", {"courier_id": COURIER_A}, key="court").status_code == 422       # clé invalide


def test_the_suggestion_is_explained_and_assigns_nothing(tokens, make_product):
    _, oid, did = ready_delivery(tokens, make_product)
    s = call("GET", f"/v1/deliveries/{did}/suggestion", tokens["logistics"])
    assert s.status_code == 200, s.text
    body = s.json()
    assert body["best"]["courier_id"] in (COURIER_A, COURIER_B) and "disponible" in body["best"]["reasons"]
    assert any("charge" in r for r in body["best"]["reasons"]) and body["note"].startswith("Règles simples")
    assert any("disponibilité non déclarée" in e for e in body["excluded"]), "les profils sans compte (indisponibles) sont écartés avec la raison"
    assert detail(tokens, did)["delivery"]["status"] == "READY" and detail(tokens, did)["delivery"]["courier_id"] is None


def test_the_counters_match_the_list_and_the_search_finds_a_delivery(tokens, make_product):
    _, oid, did = ready_delivery(tokens, make_product)
    page = call("GET", "/v1/deliveries", tokens["logistics"], params={"page_size": 100}).json()
    assert set(page["counters"]) >= {"TICKET_ISSUED", "READY", "ASSIGNED", "PICKED_UP", "IN_DELIVERY", "DELIVERED", "FAILED_ATTEMPT", "RETURNING", "RETURNED", "CANCELLED"}
    assert sum(page["counters"].values()) == page["total"], "les compteurs couvrent toutes les livraisons"
    ready = call("GET", "/v1/deliveries", tokens["logistics"], params={"state": "READY", "unassigned": "true"}).json()
    assert ready["total"] == ready["counters"]["READY"] or ready["total"] <= ready["counters"]["READY"] + ready["counters"]["TICKET_ISSUED"]
    assert any(d["id"] == did for d in ready["items"]) and all(d["status"] == "READY" for d in ready["items"])
    ticket = detail(tokens, did)["delivery"]["ticket_number"]
    assert [d["id"] for d in call("GET", "/v1/deliveries", tokens["logistics"], params={"q": ticket}).json()["items"]] == [did]
    assert call("GET", "/v1/deliveries", tokens["logistics"], params={"state": "NOPE"}).status_code == 422
    assert call("GET", "/v1/deliveries", tokens["logistics"], params={"page_size": 500}).status_code == 422


def _load(tokens, courier_id):
    return next(c for c in call("GET", "/v1/couriers", tokens["logistics"]).json() if c["id"] == courier_id)["load"]


def test_two_simultaneous_assignments_of_one_delivery_never_assign_it_twice(tokens, make_product):
    """Six affectations libérées ensemble, alternant deux livreurs : une seule réussit, la livraison n'a qu'un livreur et qu'un événement d'affectation, la charge n'augmente que d'une mission."""
    import itertools

    _, _, did = ready_delivery(tokens, make_product)
    before = _load(tokens, COURIER_A) + _load(tokens, COURIER_B)
    turn = itertools.count()
    answers, codes = burst(lambda: act(tokens, "logistics", did, "assign", {"courier_id": (COURIER_A, COURIER_B)[next(turn) % 2], "reason": "essai simultané"}))
    assert all(c in (200, 409) for c in codes), [(a.status_code, a.text[:160]) for a in answers]
    winners = {a.json()["delivery"]["courier_id"] for a in answers if a.status_code == 200}
    assert len(winners) == 1, winners                                       # un seul livreur l'emporte ; les répétitions de sa propre demande sont rejouées (200), l'autre livreur reçoit 409
    d = detail(tokens, did)
    assert d["delivery"]["status"] == "ASSIGNED" and {d["delivery"]["courier_id"]} == winners
    assert [e["type"] for e in d["events"]].count("ASSIGNED") == 1                  # un seul événement d'affectation, quel que soit le nombre de répétitions
    assert _load(tokens, COURIER_A) + _load(tokens, COURIER_B) == before + 1


def test_simultaneous_assignments_to_a_courier_at_capacity_one_never_exceed_it(tokens, make_product):
    """Livreur de capacité 1 et deux livraisons prêtes : six affectations simultanées, une seule aboutit, sa charge reste 1."""
    import itertools

    profile = call("POST", "/v1/couriers", tokens["admin"], json={"display_name": "TST-COURIER-" + uuid.uuid4().hex[:8], "zones": ["75", "69", "59", "13", "31", "33", "35", "44", "67", "06"], "capacity": 1})
    assert profile.status_code == 200, profile.text
    cid = profile.json()["id"]
    _, _, d1 = ready_delivery(tokens, make_product)
    _, _, d2 = ready_delivery(tokens, make_product)
    turn = itertools.count()
    answers, codes = burst(lambda: act(tokens, "logistics", (d1, d2)[next(turn) % 2], "assign", {"courier_id": cid, "reason": "capacité simultanée"}))
    assert all(c in (200, 409) for c in codes), [(a.status_code, a.text[:160]) for a in answers]
    won = {a.json()["delivery"]["id"] for a in answers if a.status_code == 200}
    assert len(won) == 1, won                                               # une seule livraison passe ; ses répétitions sont rejouées, l'autre reçoit COURIER_AT_CAPACITY
    assert _load(tokens, cid) == 1
    assigned = [d for d in (d1, d2) if detail(tokens, d)["delivery"]["status"] == "ASSIGNED"]
    assert len(assigned) == 1 and assigned[0] in won
    assert {a.json()["code"] for a in answers if a.status_code == 409} == {"COURIER_AT_CAPACITY"}

