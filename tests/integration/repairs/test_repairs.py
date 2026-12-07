"""repairs-service : correspondance EXPLIQUÉE, validation utilisateur avant réservation, cycle de vie, droits (objet par objet), concurrence, pannes."""
import time
import uuid
from concurrent.futures import ThreadPoolExecutor

import httpx
import pytest

from conftest import (GATEWAY, INVENTORY, REPAIRS, accept, auth, certified_unit, create_repair, docker, make_product, new_model, post, receive_unit, repair, stock,
                      su_query, sub_of, unit)


@pytest.fixture()
def sc(tokens):
    """Un modèle d'équipement et des pièces de natures différentes (valeurs uniques par test)."""
    model = new_model()
    s = {"model": model,
         "valid": make_product(tokens, "REP Pompe validée", 12000, [(model, True)]),
         "doc": make_product(tokens, "REP Pompe documentée", 8000, [(model, False)]),
         "nounit": make_product(tokens, "REP Pompe sans exemplaire", 7000, [(model, True)]),
         "dear": make_product(tokens, "REP Pompe chère", 90000, [(model, True)]),
         "other": make_product(tokens, "REP Autre machine", 5000, [("Autre " + model, True)])}
    s["u_a"] = certified_unit(tokens, s["valid"], "A")
    s["u_b"] = certified_unit(tokens, s["valid"], "B")
    s["u_doc"] = certified_unit(tokens, s["doc"], "C")
    s["u_dear"] = certified_unit(tokens, s["dear"], "A")
    receive_unit(tokens, s["nounit"])  # reçu mais JAMAIS contrôlé : ne doit pas être proposé
    return s


def test_matching_is_explained_and_reserves_nothing(tokens, sc):
    r = create_repair(tokens, "customer", sc["model"], budget_cents=50000)
    assert r.status_code == 201, r.text
    body = r.json()
    assert body["status"] == "MATCHED"
    props = body["proposals"]
    assert [p["product_id"] for p in props] == [sc["valid"], sc["doc"]]
    first, second = props
    assert first["match_type"] == "EXACT" and first["grade"] == "A" and first["score"] == 90 and first["unit_serial"] == sc["u_a"]["serial_number"]
    assert second["match_type"] == "DOCUMENTED" and second["grade"] == "C" and second["score"] == 40 and second["explanation"]["warnings"]
    for p in props:
        assert sum(c["points"] for c in p["explanation"]["criteria"]) == p["score"], "la somme des points doit égaler le score"
        assert p["explanation"]["summary"] and p["status"] == "PROPOSED"
    excluded = {e["product_id"]: " ".join(e["reasons"]) for e in body["excluded"]}
    assert set(excluded) == {sc["nounit"], sc["dear"]}                      # la pièce d'une autre machine n'est pas un candidat
    assert "aucun exemplaire" in excluded[sc["nounit"]] and "budget" in excluded[sc["dear"]]
    # RIEN n'est réservé tant que l'utilisateur n'a pas accepté
    assert unit(tokens, sc["u_a"]["id"])["status"] == "IN_STOCK" and stock(tokens, sc["valid"])["quantity_reserved"] == 0
    # un client ne voit aucune donnée d'entrepôt ; le personnel oui
    assert "warehouse_id" not in first and "unit_id" not in first
    staff = repair(tokens, "sales", body["id"]).json()["proposals"][0]
    assert staff["warehouse_id"] == 3 and staff["unit_id"] == sc["u_a"]["id"]


def test_create_is_idempotent_and_the_key_cannot_be_reused_for_another_request(tokens, sc):
    key = "idem-" + uuid.uuid4().hex
    a = create_repair(tokens, "customer", sc["model"], key=key)
    b = create_repair(tokens, "customer", sc["model"], key=key)
    assert a.status_code == b.status_code == 201 and a.json()["id"] == b.json()["id"]
    assert su_query("SELECT count(*) FROM repairs.repair_requests WHERE equipment_model = %s", (sc["model"],))[0][0] == 1
    other = create_repair(tokens, "customer", sc["model"], symptom="une autre panne", key=key)
    assert other.status_code == 409 and other.json()["code"] == "IDEMPOTENCY_KEY_REUSED"


def test_accept_is_the_explicit_user_decision_that_reserves_the_unit(tokens, sc):
    rid = create_repair(tokens, "customer", sc["model"]).json()["id"]
    detail = repair(tokens, "customer", rid).json()
    best = detail["proposals"][0]
    key = "accept-" + uuid.uuid4().hex
    r = accept(tokens, "customer", rid, best["id"], key)
    assert r.status_code == 200 and r.json()["status"] == "ACCEPTED" and r.json()["accepted_proposal_id"] == best["id"]
    assert unit(tokens, sc["u_a"]["id"])["status"] == "RESERVED" and stock(tokens, sc["valid"])["quantity_reserved"] == 1
    statuses = {p["id"]: p["status"] for p in r.json()["proposals"]}
    assert statuses[best["id"]] == "ACCEPTED" and all(s == "SUPERSEDED" or s == "ACCEPTED" for s in statuses.values())
    assert accept(tokens, "customer", rid, best["id"], key).json()["status"] == "ACCEPTED"          # rejeu idempotent
    assert stock(tokens, sc["valid"])["quantity_reserved"] == 1, "un rejeu ne réserve jamais deux fois"
    again = accept(tokens, "customer", rid, detail["proposals"][1]["id"])
    assert again.status_code == 409 and again.json()["code"] == "INVALID_STATE"
    assert [h["event_type"] for h in r.json()["history"]] == ["REQUESTED", "MATCHED", "ACCEPTED"]
    # événements d'outbox : aucun texte libre ni identité dans les charges
    ev = su_query("SELECT event_type, payload::text FROM repairs.outbox_events WHERE aggregate_id = %s ORDER BY occurred_at", (rid,))
    assert [e[0] for e in ev] == ["repair.requested", "repair.matched", "repair.accepted"]
    assert all("Fuite" not in e[1] and sub_of(tokens["customer"]) not in e[1] for e in ev)


def test_rejecting_a_proposal_reserves_nothing_and_keeps_the_others_open(tokens, sc):
    rid = create_repair(tokens, "customer", sc["model"]).json()["id"]
    props = repair(tokens, "customer", rid).json()["proposals"]
    r = post(tokens, "customer", f"/v1/repairs/{rid}/proposals/{props[0]['id']}/reject")
    assert r.status_code == 200
    st = {p["id"]: p["status"] for p in r.json()["proposals"]}
    assert st[props[0]["id"]] == "REJECTED" and st[props[1]["id"]] == "PROPOSED" and r.json()["status"] == "MATCHED"
    assert stock(tokens, sc["valid"])["quantity_reserved"] == 0
    assert post(tokens, "customer", f"/v1/repairs/{rid}/proposals/{props[0]['id']}/reject").status_code == 409


def test_a_customer_only_sees_and_acts_on_their_own_requests(tokens, sc):
    rid = create_repair(tokens, "customer", sc["model"]).json()["id"]
    pid = repair(tokens, "customer", rid).json()["proposals"][0]["id"]
    assert repair(tokens, "customer_b", rid).status_code == 404           # 404, pas 403 : l'existence n'est pas révélée
    assert accept(tokens, "customer_b", rid, pid).status_code == 404
    assert post(tokens, "customer_b", f"/v1/repairs/{rid}/cancel").status_code == 404
    assert post(tokens, "customer_b", f"/v1/repairs/{rid}/match").status_code == 404
    mine = httpx.get(f"{REPAIRS}/v1/repairs", headers=auth(tokens["customer_b"]), timeout=30).json()
    assert rid not in {x["id"] for x in mine["items"]}
    assert httpx.get(f"{REPAIRS}/v1/repairs/{rid}", timeout=30).status_code == 401
    assert repair(tokens, "catalog_manager", rid).status_code == 403
    for role in ("sales", "analyst", "logistics", "admin"):
        assert repair(tokens, role, rid).status_code == 200, role
    staff_list = httpx.get(f"{REPAIRS}/v1/repairs", headers=auth(tokens["analyst"]), timeout=30).json()
    assert rid in {x["id"] for x in staff_list["items"]}
    for role in ("analyst", "logistics"):
        assert accept(tokens, role, rid, pid).status_code == 403, role     # lecture seule sur les décisions client
    assert accept(tokens, "sales", rid, pid).json()["status"] == "ACCEPTED"   # le commercial peut décider pour le client
    for role in ("customer", "sales", "analyst"):
        assert post(tokens, role, f"/v1/repairs/{rid}/complete").status_code == 403, role


def test_two_customers_racing_for_the_last_unit_have_one_winner(tokens):
    model = new_model()
    pid = make_product(tokens, "REP Dernière pièce", 15000, [(model, True)])
    certified_unit(tokens, pid, "A")
    ra = create_repair(tokens, "customer", model).json()
    rb = create_repair(tokens, "customer_b", model).json()
    assert ra["status"] == rb["status"] == "MATCHED"
    with ThreadPoolExecutor(2) as ex:
        res = list(ex.map(lambda x: accept(tokens, x[0], x[1]["id"], x[1]["proposals"][0]["id"]), (("customer", ra), ("customer_b", rb))))
    assert sorted(r.status_code for r in res) == [200, 409]
    loser_role, loser = ("customer_b", rb) if res[0].status_code == 200 else ("customer", ra)
    lost = res[1] if res[0].status_code == 200 else res[0]
    assert lost.json()["code"] == "PROPOSAL_UNAVAILABLE"
    d = repair(tokens, loser_role, loser["id"]).json()
    assert d["status"] == "MATCHED" and d["proposals"][0]["status"] == "UNAVAILABLE"
    assert stock(tokens, pid)["quantity_reserved"] == 1
    assert post(tokens, loser_role, f"/v1/repairs/{loser['id']}/match").json()["status"] == "NO_MATCH"   # plus aucune pièce : dit clairement


def test_cancelling_an_accepted_request_returns_the_unit_to_stock(tokens, sc):
    rid = create_repair(tokens, "customer", sc["model"]).json()["id"]
    accept(tokens, "customer", rid, repair(tokens, "customer", rid).json()["proposals"][0]["id"])
    assert stock(tokens, sc["valid"])["quantity_reserved"] == 1
    c = post(tokens, "customer", f"/v1/repairs/{rid}/cancel", json={"reason": "plus besoin"})
    assert c.status_code == 200 and c.json()["status"] == "CANCELLED"
    assert unit(tokens, sc["u_a"]["id"])["status"] == "IN_STOCK" and stock(tokens, sc["valid"])["quantity_reserved"] == 0
    assert post(tokens, "customer", f"/v1/repairs/{rid}/cancel").json()["status"] == "CANCELLED"          # rejeu
    assert stock(tokens, sc["valid"])["quantity_reserved"] == 0
    assert post(tokens, "customer", f"/v1/repairs/{rid}/match").status_code == 409                          # état terminal


def test_completion_installs_the_unit_and_traces_where_it_went(tokens, sc):
    rid = create_repair(tokens, "customer", sc["model"]).json()["id"]
    accept(tokens, "customer", rid, repair(tokens, "customer", rid).json()["proposals"][0]["id"])
    assert post(tokens, "logistics", f"/v1/repairs/{rid}/complete").status_code == 200
    d = repair(tokens, "customer", rid).json()
    assert d["status"] == "COMPLETED" and d["completed_at"]
    u = unit(tokens, sc["u_a"]["id"])
    assert u["status"] == "INSTALLED" and sc["model"] in u["installed_on"]
    assert stock(tokens, sc["valid"])["quantity_on_hand"] == 1 and stock(tokens, sc["valid"])["quantity_reserved"] == 0   # reste l'exemplaire B
    assert post(tokens, "admin", f"/v1/repairs/{rid}/complete").json()["status"] == "COMPLETED"             # rejeu
    assert post(tokens, "customer", f"/v1/repairs/{rid}/cancel").status_code == 409


def test_a_reservation_lost_behind_the_back_of_repairs_brings_the_request_back_to_matched(tokens, sc):
    rid = create_repair(tokens, "customer", sc["model"]).json()["id"]
    accept(tokens, "customer", rid, repair(tokens, "customer", rid).json()["proposals"][0]["id"])
    released = httpx.post(f"{INVENTORY}/v1/inventory/units/{sc['u_a']['id']}/release", json={"reason": "stock correction"}, headers=auth(tokens["admin"]), timeout=30)
    assert released.json()["status"] == "IN_STOCK"
    d = repair(tokens, "customer", rid).json()      # la lecture réconcilie : jamais d'acceptation fantôme
    assert d["status"] == "MATCHED" and d["proposals"][0]["status"] == "UNAVAILABLE"
    assert any(h["event_type"] == "RESERVATION_LOST" for h in d["history"])
    fresh = post(tokens, "customer", f"/v1/repairs/{rid}/match").json()
    assert fresh["status"] == "MATCHED" and all(p["status"] == "PROPOSED" for p in fresh["proposals"])   # nouveau tour : seules les propositions ouvertes restent affichées
    assert sc["u_a"]["serial_number"] in [p["unit_serial"] for p in fresh["proposals"]] and fresh["proposals"][0]["rank"] == 1


def test_unknown_model_category_filter_and_known_models(tokens, sc):
    nm = create_repair(tokens, "customer", "Modèle inexistant " + uuid.uuid4().hex[:6])
    assert nm.status_code == 201 and nm.json()["status"] == "NO_MATCH" and nm.json()["proposals"] == []
    motor = create_repair(tokens, "customer", sc["model"], category="MOTOR").json()
    assert motor["status"] == "NO_MATCH" and any("catégorie" in " ".join(e["reasons"]) for e in motor["excluded"])
    models = httpx.get(f"{REPAIRS}/v1/repairs/equipment-models", headers=auth(tokens["customer"]), timeout=30).json()
    mine = next(m for m in models if m["model"] == sc["model"])
    assert mine["products"] == 4 and mine["validated"] == 3                       # valid, doc (non validée), nounit, dear
    assert httpx.get(f"{REPAIRS}/v1/repairs/equipment-models", timeout=30).status_code == 401


def test_input_validation_and_identity_from_the_token(tokens, sc):
    hdr = {**auth(tokens["customer"]), "Idempotency-Key": "k-" + uuid.uuid4().hex}
    for bad in ({"equipment_model": sc["model"], "symptom": ""}, {"equipment_model": "", "symptom": "x"}, {"equipment_model": sc["model"], "symptom": "x", "category": "ROCKET"},
                {"equipment_model": sc["model"], "symptom": "x", "budget_cents": -1}, {"symptom": "x"}):
        r = httpx.post(f"{REPAIRS}/v1/repairs", json=bad, headers=hdr, timeout=30)
        assert r.status_code == 422 and r.json()["code"] == "VALIDATION_ERROR", bad
    assert httpx.post(f"{REPAIRS}/v1/repairs", json={"equipment_model": sc["model"], "symptom": "x"}, headers=auth(tokens["customer"]), timeout=30).status_code == 422  # clé absente
    forged = httpx.post(f"{REPAIRS}/v1/repairs", json={"equipment_model": sc["model"], "symptom": "x", "created_by": "pirate", "customer_id": 1}, headers=hdr, timeout=30)
    assert forged.status_code == 201 and forged.json()["requester"] == sub_of(tokens["customer"])
    assert su_query("SELECT created_by FROM repairs.repair_requests WHERE id = %s", (forged.json()["id"],))[0][0] == sub_of(tokens["customer"])
    for role in ("catalog_manager", "logistics", "analyst"):
        assert create_repair(tokens, role, sc["model"]).status_code == 403, role
    assert httpx.get(f"{REPAIRS}/v1/repairs/{uuid.uuid4()}", headers=auth(tokens["admin"]), timeout=30).status_code == 404
    assert httpx.get(f"{REPAIRS}/v1/repairs", params={"status": "NOPE"}, headers=auth(tokens["admin"]), timeout=30).status_code == 422


def _wait_inventory(seconds=120):
    deadline = time.time() + seconds
    while time.time() < deadline:
        try:
            if httpx.get("http://127.0.0.1:8002/actuator/health/readiness", timeout=3).status_code == 200:
                return
        except httpx.HTTPError:
            pass
        time.sleep(3)
    raise AssertionError("stock-service ne redémarre pas")


def test_inventory_outage_never_reserves_a_phantom_and_a_retry_with_the_same_key_succeeds(tokens, sc):
    ok = create_repair(tokens, "customer", sc["model"]).json()
    assert ok["status"] == "MATCHED"
    pid, key = ok["proposals"][0]["id"], "retry-" + uuid.uuid4().hex
    docker("stop", "-t", "3", "reloop-market-stock-service-1")
    try:
        down = create_repair(tokens, "customer", sc["model"])                         # la recherche ne peut pas aboutir
        assert down.status_code == 201 and down.json()["status"] == "SUBMITTED" and down.json()["match_error"]
        lost = accept(tokens, "customer", ok["id"], pid, key)
        assert lost.status_code == 503 and lost.json()["code"] == "UPSTREAM_UNAVAILABLE" and lost.headers.get("retry-after")
        assert repair(tokens, "customer", ok["id"]).json()["status"] == "MATCHED"     # rien n'a changé
    finally:
        docker("start", "reloop-market-stock-service-1")
    _wait_inventory()
    assert unit(tokens, sc["u_a"]["id"])["status"] == "IN_STOCK"
    assert accept(tokens, "customer", ok["id"], pid, key).json()["status"] == "ACCEPTED"          # même clé : aboutit
    healed = post(tokens, "customer", f"/v1/repairs/{down.json()['id']}/match").json()
    assert healed["status"] == "MATCHED" and healed["match_error"] is None


def test_through_the_gateway(tokens, sc):
    hdr = {**auth(tokens["customer"]), "Idempotency-Key": "gw-" + uuid.uuid4().hex}
    r = httpx.post(f"{GATEWAY}/v1/repairs", json={"equipment_model": sc["model"], "symptom": "via la gateway"}, headers=hdr, timeout=60)
    assert r.status_code == 201 and r.json()["status"] == "MATCHED"
    assert httpx.get(f"{GATEWAY}/v1/repairs/{r.json()['id']}", headers=auth(tokens["customer_b"]), timeout=30).status_code == 404
    assert httpx.get(f"{GATEWAY}/v1/repairs", timeout=30).status_code == 401
    assert httpx.get(f"{GATEWAY}/v1/health/repairs", headers=auth(tokens["admin"]), timeout=30).json()["status"] == "UP"
    assert httpx.get(f"{GATEWAY}/v1/inventory/units", headers=auth(tokens["logistics"]), timeout=30).status_code == 200


def test_a_waiting_request_is_matched_automatically_when_a_certified_part_arrives(tokens):
    """Scénario de démonstration (étape 5) : la demande attend ; une pièce est contrôlée et certifiée ; SANS aucun appel, la demande passe d'elle-même à « propositions
    disponibles » (surveillance de repairs-service) ; rien n'est réservé : la réservation reste la décision de l'utilisateur."""
    model = new_model()
    pid = make_product(tokens, "REP Pompe attendue", 11000, [(model, True)])
    created = create_repair(tokens, "customer", model).json()
    assert created["status"] == "NO_MATCH"                                 # aucune pièce certifiée pour l'instant
    unit_row = certified_unit(tokens, pid, "A")
    deadline = time.time() + 120
    state = created
    while time.time() < deadline and state["status"] != "MATCHED":
        time.sleep(5)
        state = repair(tokens, "customer", created["id"]).json()
    assert state["status"] == "MATCHED", state["status"]
    assert [p["unit_serial"] for p in state["proposals"]] == [unit_row["serial_number"]]
    staff = repair(tokens, "admin", created["id"]).json()                   # le personnel voit l'acteur ; un client voit seulement « équipe ReLoop »
    assert any(h["actor"] == "système" and h["to_status"] == "MATCHED" for h in staff["history"])
    assert not any(p["status"] == "ACCEPTED" for p in state["proposals"])  # aucune réservation sans décision
    assert unit(tokens, unit_row["id"])["status"] == "IN_STOCK"


def test_repair_creation_gives_location_and_links_that_follow_the_state(tokens):
    created = create_repair(tokens, "customer", new_model())
    assert created.status_code == 201, created.text
    rid = created.json()["id"]
    assert created.headers["Location"] == f"/v1/repairs/{rid}"
    links = repair(tokens, "customer", rid).json()["_links"]
    assert links["self"] == {"href": created.headers["Location"], "method": "GET"} and {"match", "cancel"} <= set(links) and "complete" not in links
    cancelled = post(tokens, "customer", links["cancel"]["href"], json={})
    assert cancelled.status_code == 200, cancelled.text
    assert set(cancelled.json()["_links"]) == {"self", "collection"}


def test_two_simultaneous_completions_write_one_history_line_and_one_event(tokens, sc):
    rid = create_repair(tokens, "customer", sc["model"]).json()["id"]
    assert accept(tokens, "customer", rid, repair(tokens, "customer", rid).json()["proposals"][0]["id"]).status_code == 200
    with ThreadPoolExecutor(max_workers=4) as pool:
        answers = list(pool.map(lambda _: post(tokens, "logistics", f"/v1/repairs/{rid}/complete"), range(4)))
    assert [r.status_code for r in answers] == [200] * 4, [r.text[:200] for r in answers]
    assert {r.json()["status"] for r in answers} == {"COMPLETED"}
    assert su_query("SELECT count(*) FROM repairs.repair_events WHERE request_id = %s AND event_type = 'COMPLETED'", (rid,)) == [(1,)]
    assert su_query("SELECT count(*) FROM repairs.outbox_events WHERE aggregate_id = %s AND event_type = 'repair.completed'", (rid,)) == [(1,)]
