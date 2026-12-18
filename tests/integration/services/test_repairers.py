"""Réparateurs partenaires (B2B, ADR-044) sur la pile réelle : annuaire par secteur, droits par rôle, rapprochement d'un dossier avec un réparateur du bon domaine, contact (e-mail capté par Mailpit),
suivi jusqu'à la fin, rejeu sans doublon, conflits. Keycloak, PostgreSQL, passerelle et repairs-service RÉELS."""
import time
import uuid

import httpx
import pytest

from conftest import auth, tokens  # noqa: F401  (fixture `tokens`)
from run_guard import new_sku  # noqa: E402

GATEWAY = "http://127.0.0.1:18081"
MAILPIT = "http://127.0.0.1:18025"
pytestmark = pytest.mark.integration


def api(method, path, token, **kw):
    return httpx.request(method, f"{GATEWAY}{path}", headers={**auth(token), **kw.pop("headers", {})}, timeout=60, **kw)


def new_repairer(tokens, **over):
    rid = str(uuid.uuid4())
    body = {"name": f"{new_sku('REP')} Atelier", "contact_name": "Contact Test", "email": f"{uuid.uuid4().hex[:10]}@repairer.reloop.example", "phone": "+33 1 00 00 00 01", "city": "Test-sur-Mer",
            "country": "FR", "sectors": ["RAIL"], "categories": ["MOTOR"], "availability": "AVAILABLE", "max_open_jobs": 2, "active": True, **over}
    r = api("PUT", f"/v1/repairers/{rid}", tokens["sales"], json=body)
    assert r.status_code == 201, r.text
    return rid, body


def new_request(tokens, **over):
    """Un dossier du client dans un secteur rare (RAIL) : seuls les réparateurs de test et le réparateur ferroviaire de démonstration sont éligibles."""
    model = api("GET", "/v1/repairs/equipment-models", tokens["customer"]).json()
    body = {"equipment_model": model[0]["model"] if model else "Machine Test", "symptom": "Bruit anormal au démarrage", "category": "MOTOR", "sector": "RAIL", **over}
    r = api("POST", "/v1/repairs", tokens["customer"], json=body, headers={"Idempotency-Key": f"t-{uuid.uuid4().hex}"})
    assert r.status_code == 201, r.text
    return r.json()["id"]


def test_the_directory_is_filtered_by_sector_and_the_customer_never_sees_contact_details(tokens):
    staff = api("GET", "/v1/repairers", tokens["sales"], params={"sector": "AERONAUTICS"}).json()
    assert staff["total"] >= 2 and all("AERONAUTICS" in r["sectors"] for r in staff["items"]) and all(r["email"] for r in staff["items"])
    customer = api("GET", "/v1/repairers", tokens["customer"], params={"sector": "MARITIME"}).json()
    assert customer["items"], "des réparateurs maritimes sont joignables"
    assert all(r["availability"] != "UNAVAILABLE" for r in customer["items"]), "un réparateur indisponible n'est pas proposé à un client"
    assert not any({"email", "phone", "contact_name", "open_jobs"} & set(r) for r in customer["items"])
    assert api("GET", "/v1/repairers", tokens["analyst"]).status_code == 200


def test_only_admin_and_sales_write_the_directory_and_the_put_is_replayable(tokens):
    rid, body = new_repairer(tokens)
    again = api("PUT", f"/v1/repairers/{rid}", tokens["admin"], json={**body, "city": "Autre ville"})
    assert again.status_code == 200 and again.json()["city"] == "Autre ville" and again.json()["version"] == 1
    other = api("PUT", f"/v1/repairers/{uuid.uuid4()}", tokens["sales"], json=body)
    assert other.status_code == 409 and other.json()["code"] == "REPAIRER_NAME_TAKEN"
    for role in ("customer", "logistics", "analyst"):
        assert api("PUT", f"/v1/repairers/{uuid.uuid4()}", tokens[role], json=body).status_code == 403, role
    assert api("PUT", f"/v1/repairers/{rid}", tokens["sales"], json={**body, "sectors": []}).status_code == 422
    assert api("GET", f"/v1/repairers/{rid}", tokens["customer"]).status_code == 403
    assert api("PUT", f"/v1/repairers/{rid}/availability", tokens["sales"], json={"availability": "UNAVAILABLE"}).json()["availability"] == "UNAVAILABLE"


def test_suggestions_rank_the_right_domain_and_explain_who_is_left_out(tokens):
    good, _ = new_repairer(tokens, name=f"{new_sku('REP')} Rail Moteurs")
    wrong, _ = new_repairer(tokens, name=f"{new_sku('REP')} Auto", sectors=["AUTOMOTIVE"])
    down, _ = new_repairer(tokens, name=f"{new_sku('REP')} Rail Hors service", availability="UNAVAILABLE")
    request = new_request(tokens)
    s = api("GET", f"/v1/repairs/{request}/repairer-suggestions", tokens["sales"]).json()
    ids = [x["repairer"]["id"] for x in s["suggestions"]]
    assert good in ids and wrong not in ids and down not in ids
    assert all("RAIL" in x["repairer"]["sectors"] and x["reasons"] for x in s["suggestions"]) and s["suggestions"] == sorted(s["suggestions"], key=lambda x: (-x["score"], x["repairer"]["name"]))
    excluded = {x["repairer"]["id"]: x["excluded_because"] for x in s["excluded"]}
    assert any("RAIL" in w for w in excluded.get(wrong, [])) and "indisponible" in " ".join(excluded.get(down, []))
    assert api("GET", f"/v1/repairs/{request}/repairer-suggestions", tokens["customer"]).status_code == 403


def test_contact_follow_up_to_the_end_with_mail_replay_and_conflicts(tokens):
    first, body = new_repairer(tokens, name=f"{new_sku('REP')} Premier")
    second, _ = new_repairer(tokens, name=f"{new_sku('REP')} Second")
    request = new_request(tokens)
    put = lambda rid, **kw: api("PUT", f"/v1/repairs/{request}/assignment", tokens["sales"], json={"repairer_id": rid, **kw})  # noqa: E731
    status = lambda to, role="sales", **kw: api("PUT", f"/v1/repairs/{request}/assignment/status", tokens[role], json={"status": to, **kw})  # noqa: E731

    created = put(first, note="Merci de confirmer votre disponibilité")
    assert created.status_code == 201 and created.json()["status"] == "CONTACTED"
    assignment_id = created.json()["id"]
    assert put(first).status_code == 200 and put(first).json()["id"] == assignment_id, "même réparateur : même intervention, aucun doublon"
    conflict = put(second)
    assert conflict.status_code == 409 and conflict.json()["code"] == "ASSIGNMENT_ACTIVE"
    assert api("PUT", f"/v1/repairs/{request}/assignment", tokens["logistics"], json={"repairer_id": second}).status_code == 403

    deadline, mail = time.time() + 15, None
    while time.time() < deadline and not mail:
        found = httpx.get(f"{MAILPIT}/api/v1/search", params={"query": f"to:{body['email']}"}, timeout=10).json()
        mail = found["messages"][0] if found.get("messages") else None
        time.sleep(1)
    assert mail and "Demande d'intervention" in mail["Subject"], "le réparateur reçoit un e-mail (boîte de capture)"

    seen = api("GET", f"/v1/repairs/{request}", tokens["customer"]).json()
    assert seen["sector"] == "RAIL" and seen["assignment"]["status"] == "CONTACTED"
    assert "phone" not in seen["assignment"]["repairer"] and "note" not in seen["assignment"], "avant l'acceptation, le client ne voit ni coordonnées ni note interne"
    assert any(h["event_type"] == "REPAIRER_CONTACTED" for h in seen["history"])

    assert status("COMPLETED").status_code == 409, "on ne saute pas d'étape"
    assert status("ACCEPTED", note="Disponible la semaine prochaine").status_code == 200
    assert status("ACCEPTED").status_code == 200, "rejeu : même état, même réponse"
    accepted = api("GET", f"/v1/repairs/{request}", tokens["customer"]).json()["assignment"]
    assert accepted["status"] == "ACCEPTED" and accepted["repairer"]["phone"] == body["phone"] and "email" not in accepted["repairer"]
    assert status("IN_PROGRESS").status_code == 200 and status("COMPLETED").status_code == 200
    done = api("GET", f"/v1/repairs/{request}", tokens["sales"]).json()
    assert done["assignment"]["status"] == "COMPLETED" and done["assignment"]["note"]
    assert [h["event_type"] for h in done["history"] if h["event_type"].startswith("REPAIRER_")] == ["REPAIRER_CONTACTED", "REPAIRER_ACCEPTED", "REPAIRER_STARTED", "REPAIRER_COMPLETED"]
    assert status("CANCELLED").status_code == 409, "une intervention terminée ne se rouvre pas"


def test_a_declined_job_frees_the_case_for_another_repairer(tokens):
    first, _ = new_repairer(tokens, name=f"{new_sku('REP')} Refuse")
    second, _ = new_repairer(tokens, name=f"{new_sku('REP')} Accepte")
    request = new_request(tokens)
    assert api("PUT", f"/v1/repairs/{request}/assignment", tokens["admin"], json={"repairer_id": first}).status_code == 201
    assert api("PUT", f"/v1/repairs/{request}/assignment/status", tokens["admin"], json={"status": "DECLINED"}).status_code == 200
    assert api("GET", f"/v1/repairs/{request}", tokens["customer"]).json()["assignment"]["status"] == "DECLINED"
    again = api("PUT", f"/v1/repairs/{request}/assignment", tokens["admin"], json={"repairer_id": second})
    assert again.status_code == 201 and again.json()["repairer"]["id"] == second


def test_a_repairer_at_full_load_or_unavailable_cannot_be_contacted(tokens):
    busy, _ = new_repairer(tokens, name=f"{new_sku('REP')} Charge", max_open_jobs=1)
    r1, r2 = new_request(tokens), new_request(tokens)
    assert api("PUT", f"/v1/repairs/{r1}/assignment", tokens["sales"], json={"repairer_id": busy}).status_code == 201
    full = api("PUT", f"/v1/repairs/{r2}/assignment", tokens["sales"], json={"repairer_id": busy})
    assert full.status_code == 409 and full.json()["code"] == "REPAIRER_NOT_AVAILABLE" and "charge maximale" in full.json()["detail"]


def test_the_directory_of_another_customer_case_is_not_reachable(tokens):
    request = new_request(tokens)
    assert api("GET", f"/v1/repairs/{request}", tokens["customer_b"]).status_code == 404
    assert api("GET", f"/v1/repairs/{request}/repairer-suggestions", tokens["customer_b"]).status_code == 403
