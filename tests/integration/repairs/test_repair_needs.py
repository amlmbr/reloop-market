"""Besoin complété et couverture par besoin (ADR-032) : quantité, urgence, échéance, documents ; pièce principale ET pièces complémentaires proposées, réservées et installées ;
un dossier n'est « couvert » que lorsque TOUS ses besoins le sont ; jamais de double attribution d'un exemplaire ; réservation partielle défaite."""
import datetime

import httpx

from conftest import REPAIRS, accept, auth, certified_unit, create_repair, make_product, new_model, post, repair, unit


def two_parts(tokens, units_pump=1, units_motor=1):
    model = new_model()
    pump = make_product(tokens, "REP Pompe", 12000, [(model, True)], category="PUMP")
    motor = make_product(tokens, "REP Moteur", 30000, [(model, True)], category="MOTOR")
    return {"model": model, "pump": pump, "motor": motor,
            "pump_units": [certified_unit(tokens, pump, "A") for _ in range(units_pump)],
            "motor_units": [certified_unit(tokens, motor, "A") for _ in range(units_motor)]}


def proposals_for(body, need):
    return [p for p in body["proposals"] if p["need_category"] == need and p["status"] == "PROPOSED"]


def test_the_new_fields_are_stored_validated_and_defaulted(tokens):
    model = new_model()
    due = (datetime.date.today() + datetime.timedelta(days=10)).isoformat()
    docs = [{"name": "Photo de la plaque", "kind": "PHOTO", "url": "https://exemple.test/plaque.jpg"}, {"name": "Notice constructeur", "kind": "MANUAL"}]
    r = create_repair(tokens, "customer", model, quantity=3, urgency="HIGH", due_date=due, documents=docs)
    assert r.status_code == 201, r.text
    b = r.json()
    assert (b["quantity"], b["urgency"], b["due_date"], b["overdue"]) == (3, "HIGH", due, False)
    assert [d["name"] for d in b["documents"]] == ["Photo de la plaque", "Notice constructeur"]
    d = create_repair(tokens, "customer", new_model()).json()
    assert (d["quantity"], d["urgency"], d["due_date"], d["documents"]) == (1, "NORMAL", None, [])
    for bad in ({"quantity": 0}, {"quantity": 21}, {"urgency": "URGENT"}, {"due_date": "2020-01-01"}, {"due_date": "demain"},
                {"documents": [{"name": "x", "url": "http://non-https.test/a"}]}, {"documents": [{"name": "x"}] * 6}, {"documents": [{"name": "", "kind": "PHOTO"}]},
                {"documents": [{"name": "x", "kind": "VIRUS"}]}):
        r = create_repair(tokens, "customer", new_model(), **bad)
        assert r.status_code == 422, (bad, r.text)


def test_the_workshop_list_filters_by_urgency_sorts_by_priority_and_flags_overdue(tokens):
    ids = {}
    for urgency in ("LOW", "CRITICAL", "NORMAL", "HIGH"):
        ids[urgency] = create_repair(tokens, "customer", new_model(), urgency=urgency).json()["id"]
    page = httpx.get(f"{REPAIRS}/v1/repairs", params={"sort": "priority", "page_size": 100}, headers=auth(tokens["logistics"]), timeout=30).json()
    order = [i["id"] for i in page["items"] if i["id"] in ids.values()]
    assert order == [ids["CRITICAL"], ids["HIGH"], ids["NORMAL"], ids["LOW"]], "priorité : critique, haute, normale, basse"
    crit = httpx.get(f"{REPAIRS}/v1/repairs", params={"urgency": "CRITICAL", "page_size": 100}, headers=auth(tokens["logistics"]), timeout=30).json()
    assert ids["CRITICAL"] in [i["id"] for i in crit["items"]] and all(i["urgency"] == "CRITICAL" for i in crit["items"])
    assert httpx.get(f"{REPAIRS}/v1/repairs", params={"urgency": "X"}, headers=auth(tokens["logistics"]), timeout=30).status_code == 422
    assert httpx.get(f"{REPAIRS}/v1/repairs", params={"sort": "x"}, headers=auth(tokens["logistics"]), timeout=30).status_code == 422
    # échéance dépassée : l'API refuse une échéance passée, mais une échéance peut passer en cours de route (simulée en base)
    from conftest import pg_superuser
    with pg_superuser() as c:
        c.autocommit = True
        c.execute("UPDATE repairs.repair_requests SET due_date = current_date - 2 WHERE id = %s", (ids["NORMAL"],))
    late = httpx.get(f"{REPAIRS}/v1/repairs", params={"overdue": "true", "page_size": 100}, headers=auth(tokens["logistics"]), timeout=30).json()
    assert ids["NORMAL"] in [i["id"] for i in late["items"]] and all(i["overdue"] for i in late["items"])
    assert repair(tokens, "customer", ids["NORMAL"]).json()["overdue"] is True
    # un client ne voit que ses dossiers, même avec les filtres du personnel
    other = httpx.get(f"{REPAIRS}/v1/repairs", params={"sort": "priority", "page_size": 100}, headers=auth(tokens["customer_b"]), timeout=30).json()
    assert not set(ids.values()) & {i["id"] for i in other["items"]}


def test_every_need_is_proposed_covered_one_by_one_and_the_request_is_complete_only_when_all_are(tokens):
    s = two_parts(tokens)
    body = create_repair(tokens, "customer", s["model"], category="PUMP", additional_categories=["MOTOR"]).json()
    rid = body["id"]
    assert body["status"] == "MATCHED" and body["coverage"] == {"required": 2, "covered": 0, "complete": False, "missing": ["PUMP", "MOTOR"]}
    pump_p, motor_p = proposals_for(body, "PUMP"), proposals_for(body, "MOTOR")
    assert len(pump_p) == 1 and len(motor_p) == 1 and pump_p[0]["product_id"] == s["pump"] and motor_p[0]["product_id"] == s["motor"]
    assert [n["stage"] for n in body["needs"]] == ["PROPOSED", "PROPOSED"], "proposition ≠ réservation"
    assert unit(tokens, s["pump_units"][0]["id"])["status"] == "IN_STOCK"
    # couvrir la pièce principale seulement : le dossier n'est PAS entièrement couvert
    r = accept(tokens, "customer", rid, pump_p[0]["id"])
    assert r.status_code == 200, r.text
    b = r.json()
    assert b["status"] == "MATCHED" and b["coverage"]["covered"] == 1 and b["coverage"]["missing"] == ["MOTOR"] and not b["coverage"]["complete"]
    assert [n["stage"] for n in b["needs"]] == ["RESERVED", "PROPOSED"]
    assert unit(tokens, s["pump_units"][0]["id"])["status"] == "RESERVED" and unit(tokens, s["motor_units"][0]["id"])["status"] == "IN_STOCK"
    assert len(proposals_for(b, "MOTOR")) == 1, "les propositions de l'autre besoin restent ouvertes"
    assert post(tokens, "logistics", f"/v1/repairs/{rid}/complete").status_code == 409, "pas de clôture tant qu'un besoin n'est pas couvert"
    # rejeu : même décision, aucun second effet
    assert accept(tokens, "customer", rid, pump_p[0]["id"]).json()["coverage"]["covered"] == 1
    # le second besoin couvre le dossier
    r = accept(tokens, "customer", rid, motor_p[0]["id"])
    assert r.status_code == 200, r.text
    b = r.json()
    assert b["status"] == "ACCEPTED" and b["coverage"]["complete"] and len(b["accepted_proposal_ids"]) == 2
    assert unit(tokens, s["motor_units"][0]["id"])["status"] == "RESERVED"
    assert [h["event_type"] for h in b["history"]][-2:] == ["NEED_COVERED", "ACCEPTED"]
    # consommation réelle : tous les exemplaires sont installés à la clôture
    done = post(tokens, "logistics", f"/v1/repairs/{rid}/complete").json()
    assert done["status"] == "COMPLETED" and [n["stage"] for n in done["needs"]] == ["INSTALLED", "INSTALLED"]
    assert unit(tokens, s["pump_units"][0]["id"])["status"] == "INSTALLED" and unit(tokens, s["motor_units"][0]["id"])["status"] == "INSTALLED"
    assert post(tokens, "logistics", f"/v1/repairs/{rid}/complete").json()["status"] == "COMPLETED"       # rejeu


def test_a_need_without_any_certified_unit_stays_uncovered_and_explained(tokens):
    s = two_parts(tokens, units_motor=0)
    body = create_repair(tokens, "customer", s["model"], category="PUMP", additional_categories=["MOTOR"]).json()
    assert body["status"] == "MATCHED" and len(proposals_for(body, "PUMP")) == 1 and proposals_for(body, "MOTOR") == []
    assert body["coverage"]["missing"] == ["PUMP", "MOTOR"]
    assert any(e["need_category"] == "MOTOR" and "aucun exemplaire" in " ".join(e["reasons"]) for e in body["excluded"])
    b = accept(tokens, "customer", body["id"], proposals_for(body, "PUMP")[0]["id"]).json()
    assert b["status"] == "MATCHED" and b["coverage"]["missing"] == ["MOTOR"], "jamais « couvert » avec un besoin sans pièce"
    assert [n["stage"] for n in b["needs"]] == ["RESERVED", "NONE"]
    # annuler un dossier partiellement couvert rend l'exemplaire déjà réservé
    c = post(tokens, "customer", f"/v1/repairs/{body['id']}/cancel").json()
    assert c["status"] == "CANCELLED" and unit(tokens, s["pump_units"][0]["id"])["status"] == "IN_STOCK"


def test_a_quantity_reserves_that_many_units_or_is_not_proposed(tokens):
    model = new_model()
    pid = make_product(tokens, "REP Pompe", 12000, [(model, True)])
    units = [certified_unit(tokens, pid, "A") for _ in range(3)]
    body = create_repair(tokens, "customer", model, quantity=2).json()
    p = body["proposals"][0]
    assert p["quantity"] == 2 and "× 2" in p["explanation"]["summary"]
    r = accept(tokens, "customer", body["id"], p["id"])
    assert r.status_code == 200, r.text
    b = r.json()
    assert b["status"] == "ACCEPTED"
    states = sorted(unit(tokens, u["id"])["status"] for u in units)
    assert states == ["IN_STOCK", "RESERVED", "RESERVED"], "deux exemplaires réservés, le troisième reste en stock"
    # une autre demande de 2 : il n'en reste qu'un, la pièce n'est pas proposée (et la raison est dite)
    other = create_repair(tokens, "customer_b", model, quantity=2).json()
    assert other["status"] == "NO_MATCH" and other["proposals"] == []
    assert any("quantité demandée : 2" in " ".join(e["reasons"]) and "1 exemplaire" in " ".join(e["reasons"]) for e in other["excluded"])
    # clôture : les deux exemplaires sont installés
    assert post(tokens, "logistics", f"/v1/repairs/{body['id']}/complete").json()["status"] == "COMPLETED"
    assert sorted(unit(tokens, u["id"])["status"] for u in units) == ["INSTALLED", "INSTALLED", "IN_STOCK"]


def test_a_partial_reservation_is_undone_when_one_unit_is_taken_in_the_meantime(tokens):
    model = new_model()
    pid = make_product(tokens, "REP Pompe", 12000, [(model, True)])
    units = [certified_unit(tokens, pid, "A") for _ in range(2)]
    body = create_repair(tokens, "customer", model, quantity=2).json()
    p = body["proposals"][0]
    # un autre dossier prend le SECOND exemplaire entre la proposition et l'acceptation
    import httpx as _h
    from conftest import INVENTORY
    taken = body["proposals"][0]["unit_serial"]
    second = next(u for u in units if u["serial_number"] != taken)
    r = _h.post(f"{INVENTORY}/v1/inventory/units/{second['id']}/reserve", json={"repair_id": "00000000-0000-4000-8000-0000000000aa"}, headers=auth(tokens["service_account"]) | {"Idempotency-Key": "rn-" + second["id"]}, timeout=30)
    assert r.status_code in (200, 201), r.text
    refused = accept(tokens, "customer", body["id"], p["id"])
    assert refused.status_code == 409 and refused.json()["code"] == "PROPOSAL_UNAVAILABLE", refused.text
    first = next(u for u in units if u["serial_number"] == taken)
    assert unit(tokens, first["id"])["status"] == "IN_STOCK", "le premier exemplaire n'est pas resté réservé : pas de « 1 exemplaire sur 2 »"


def test_one_unit_is_never_attributed_to_two_requests(tokens):
    model = new_model()
    pid = make_product(tokens, "REP Pompe", 12000, [(model, True)])
    u = certified_unit(tokens, pid, "A")
    a = create_repair(tokens, "customer", model).json()
    b = create_repair(tokens, "customer_b", model).json()
    assert a["proposals"][0]["unit_serial"] == b["proposals"][0]["unit_serial"] == u["serial_number"], "les deux dossiers se voient proposer le même exemplaire (une proposition ne réserve rien)"
    assert accept(tokens, "customer", a["id"], a["proposals"][0]["id"]).status_code == 200
    late = accept(tokens, "customer_b", b["id"], b["proposals"][0]["id"])
    assert late.status_code == 409 and late.json()["code"] == "PROPOSAL_UNAVAILABLE", late.text
    assert unit(tokens, u["id"])["status"] == "RESERVED"
