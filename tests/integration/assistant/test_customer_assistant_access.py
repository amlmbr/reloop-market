"""Accès à l'assistant CLIENT : preuves FONCTIONNELLES, pas seulement « la route existe ».
Pile réelle (assistant-service, passerelle NGINX, Keycloak, PostgreSQL). Demandes traitées par règles : résultats déterministes, sans dépendre du modèle.

1. chaque opération `/v1/customer-assistant/*` du contrat est EXERCÉE par le client propriétaire avec un effet vérifié (liste de couverture dérivée du contrat) ;
2. un AUTRE client ne peut ni lire, ni modifier, ni supprimer, ni annuler, ni reprendre, ni accuser les objets du propriétaire (et le propriétaire les retrouve intacts) ;
3. aucun rôle interne ni le compte de service n'obtient quoi que ce soit des routes client (ni lecture, ni écriture), en direct et par la passerelle ;
4. un client n'obtient rien des routes de l'assistant du personnel."""
import re
import time
import uuid
from pathlib import Path

import httpx
import pytest
import yaml

from assistant_support import ASSISTANT, GATEWAY, H, kc

SPEC = yaml.safe_load((Path(__file__).resolve().parents[3] / "Backend" / "contracts" / "openapi" / "reloop-api.v1.yaml").read_text(encoding="utf-8"))
CUSTOMER_OPS = sorted((m.upper(), p) for p, v in SPEC["paths"].items() if p.startswith("/v1/customer-assistant") for m in v if m in ("get", "post", "put", "delete"))
STAFF_OPS = sorted((m.upper(), p) for p, v in SPEC["paths"].items() if p.startswith("/v1/assistant") for m in v if m in ("get", "post", "put", "delete"))
INTERNAL = ("admin", "analyst", "logistics", "sales", "catalog_manager", "service")
CUSTOMER_API = f"{ASSISTANT}/v1/customer-assistant"


@pytest.fixture(scope="module")
def toks():
    pw = kc.seed_password()
    t = {"a": kc.login("reloop-customer-web", "customer.a", pw).access_token, "b": kc.login("reloop-customer-web", "customer.b", pw).access_token}
    for name, user in (("admin", "admin.demo"), ("analyst", "analyst.demo"), ("logistics", "logistics.demo"), ("sales", "sales.demo"), ("catalog_manager", "catalog.demo")):
        t[name] = kc.login("reloop-admin-web", user, pw).access_token
    t["service"] = kc.service_token()["access_token"]
    return t


def chat(token, message, conversation_id=None):
    body = {"message": message, **({"conversation_id": conversation_id} if conversation_id else {})}
    r = httpx.post(f"{CUSTOMER_API}/chat", json=body, headers=H(token, **{"Idempotency-Key": uuid.uuid4().hex}), timeout=30)
    assert r.status_code == 202, r.text
    acc, end = r.json(), time.time() + 120
    while time.time() < end:
        t = httpx.get(f"{CUSTOMER_API}/tasks/{acc['task_id']}", headers=H(token), timeout=30).json()
        if t["state"] in ("done", "failed", "cancelled", "partial"):
            return {**t, "task_id": acc["task_id"], "conversation_id": acc["conversation_id"]}
        time.sleep(1)
    raise AssertionError("tâche non terminée")


@pytest.fixture(scope="module")
def owned(toks):
    """Les objets du client A : une conversation, sa tâche terminée et une action d'interface autorisée."""
    t = chat(toks["a"], "Ouvre mon panier")
    assert t["state"] == "done" and t["result"]["actions"], t
    return {"cid": t["conversation_id"], "tid": t["task_id"], "aid": t["result"]["actions"][0]["action_id"]}


def concrete(path, owned):
    ids = {"tid": owned["tid"], "task_id": owned["tid"], "cid": owned["cid"], "conversation_id": owned["cid"], "aid": owned["aid"], "action_id": owned["aid"]}
    return re.sub(r"\{(\w+)\}", lambda m: ids.get(m.group(1), str(uuid.uuid4())), path)


def call(method, url, token=None, **kw):
    headers = H(token, **{"Idempotency-Key": uuid.uuid4().hex}) if token else {}
    if method in ("POST", "PUT") and "json" not in kw:
        kw["json"] = {}
    return httpx.request(method, url, headers=headers, timeout=30, **kw)


# ---- 1. le propriétaire exerce réellement chaque opération ---------------------------------------------------------------------------------
EXERCISED = {"GET /v1/customer-assistant/status", "POST /v1/customer-assistant/chat", "GET /v1/customer-assistant/tasks/{task_id}", "POST /v1/customer-assistant/tasks/{task_id}/cancel",
             "POST /v1/customer-assistant/tasks/{task_id}/resume", "GET /v1/customer-assistant/conversations", "GET /v1/customer-assistant/conversations/{conversation_id}",
             "DELETE /v1/customer-assistant/conversations/{conversation_id}", "GET /v1/customer-assistant/ui-routes", "POST /v1/customer-assistant/actions/{action_id}/ack",
             "GET /v1/customer-assistant/preferences", "PUT /v1/customer-assistant/preferences", "DELETE /v1/customer-assistant/preferences"}


def test_the_functional_checks_cover_exactly_the_operations_of_the_contract():
    declared = {f"{m} {p}" for m, p in CUSTOMER_OPS}
    assert declared == EXERCISED, f"opérations sans preuve fonctionnelle : {declared - EXERCISED} ; preuves sans opération : {EXERCISED - declared}"
    assert all(SPEC["paths"][p][m.lower()]["x-roles"] == ["customer"] for m, p in CUSTOMER_OPS)       # le contrat réserve chaque route au rôle customer


@pytest.mark.parametrize("base", [ASSISTANT, GATEWAY], ids=["service direct", "passerelle NGINX"])
def test_the_owner_really_uses_every_customer_assistant_route(toks, owned, base):
    a, api = toks["a"], f"{base}/v1/customer-assistant"
    st = call("GET", f"{api}/status", a)
    assert st.status_code == 200 and st.json()["state"] in ("READY", "UNAVAILABLE") and st.json()["limits"]
    routes = call("GET", f"{api}/ui-routes", a).json()["routes"]
    assert routes and all(r["route_id"].startswith("shop_") for r in routes)
    task = call("GET", f"{api}/tasks/{owned['tid']}", a)
    assert task.status_code == 200 and task.json()["state"] == "done" and task.json()["result"]["actions"][0]["action_id"] == owned["aid"]
    assert owned["cid"] in {c["id"] for c in call("GET", f"{api}/conversations", a).json()["items"]}
    conv = call("GET", f"{api}/conversations/{owned['cid']}", a).json()
    assert conv["id"] == owned["cid"] and [m["role"] for m in conv["messages"]][:2] == ["user", "assistant"] and "panier" in conv["messages"][0]["content"].lower()
    resume = call("POST", f"{api}/tasks/{owned['tid']}/resume", a)
    assert resume.status_code == 409 and resume.json()["code"] == "TASK_NOT_INTERRUPTED"                    # une tâche terminée ne se « reprend » pas
    cancel = call("POST", f"{api}/tasks/{owned['tid']}/cancel", a)
    assert cancel.status_code in (200, 409)
    assert call("GET", f"{api}/tasks/{owned['tid']}", a).json()["state"] == "done"                          # annuler une tâche terminée ne la modifie pas


def test_an_action_is_acknowledged_once_by_its_owner_and_never_twice(toks):
    t = chat(toks["a"], "Ouvre mon panier")                                      # action fraîche : l'accusé change son état une seule fois
    aid = t["result"]["actions"][0]["action_id"]
    assert call("POST", f"{CUSTOMER_API}/actions/{aid}/ack", toks["a"], json={"state": "executed"}).status_code == 200
    again = call("POST", f"{CUSTOMER_API}/actions/{aid}/ack", toks["a"], json={"state": "executed"})
    assert again.status_code == 409                                              # un accusé ne se rejoue pas
    assert call("POST", f"{CUSTOMER_API}/actions/{aid}/ack", toks["b"], json={"state": "executed"}).status_code == 404


def test_preferences_and_deletion_have_real_effects_for_the_owner(toks):
    a, api = toks["a"], CUSTOMER_API
    call("DELETE", f"{api}/preferences", a)
    assert call("PUT", f"{api}/preferences", a, json={"key": "language", "value": "fr"}).json()["preferences"] == {"language": "fr"}
    assert call("GET", f"{api}/preferences", a).json()["preferences"] == {"language": "fr"}
    assert call("PUT", f"{api}/preferences", a, json={"key": "color", "value": "red"}).status_code == 422             # clé hors liste fermée : refusée
    assert call("PUT", f"{api}/preferences", a, json={"key": "language", "value": "xx"}).status_code == 422           # valeur hors liste : refusée
    assert call("GET", f"{api}/preferences", a).json()["preferences"] == {"language": "fr"}                          # rien n'a été enregistré par les refus
    assert call("GET", f"{api}/preferences", toks["b"]).json()["preferences"] == {}                                    # B ne voit pas celles de A
    assert call("DELETE", f"{api}/preferences", a).json()["deleted"] == 1 and call("GET", f"{api}/preferences", a).json()["preferences"] == {}
    t = chat(a, "Ouvre mon panier")
    assert call("DELETE", f"{api}/conversations/{t['conversation_id']}", a).status_code == 204
    assert call("GET", f"{api}/conversations/{t['conversation_id']}", a).status_code == 404


# ---- 2. un autre client n'a aucune prise sur les objets du propriétaire ------------------------------------------------------------------
def test_another_customer_can_neither_read_nor_change_nor_delete_the_owners_objects(toks, owned):
    b = toks["b"]
    for method, path in (("GET", "conversations/{cid}"), ("DELETE", "conversations/{cid}"), ("GET", "tasks/{tid}"), ("POST", "tasks/{tid}/cancel"),
                         ("POST", "tasks/{tid}/resume"), ("POST", "actions/{aid}/ack")):
        url = f"{CUSTOMER_API}/" + path.format(**owned)
        r = call(method, url, b, **({"json": {"state": "executed"}} if "ack" in path else {}))
        assert r.status_code == 404, f"{method} {path} : {r.status_code} {r.text[:120]}"                       # introuvable : l'existence même n'est pas révélée
    assert owned["cid"] not in {c["id"] for c in call("GET", f"{CUSTOMER_API}/conversations", b).json()["items"]}
    # le propriétaire retrouve tout, intact
    assert call("GET", f"{CUSTOMER_API}/conversations/{owned['cid']}", toks["a"]).status_code == 200
    assert call("GET", f"{CUSTOMER_API}/tasks/{owned['tid']}", toks["a"]).json()["state"] == "done"
    # écrire dans la conversation d'autrui n'est pas possible non plus : introuvable, et rien n'est ajouté
    r = httpx.post(f"{CUSTOMER_API}/chat", json={"message": "bonjour", "conversation_id": owned["cid"]}, headers=H(b, **{"Idempotency-Key": uuid.uuid4().hex}), timeout=30)
    assert r.status_code == 404, r.text
    msgs = call("GET", f"{CUSTOMER_API}/conversations/{owned['cid']}", toks["a"]).json()["messages"]
    assert not any(m["content"] == "bonjour" for m in msgs)


# ---- 3. les rôles internes restent refusés sur toutes les routes client --------------------------------------------------------------
@pytest.mark.parametrize("base", [ASSISTANT, GATEWAY], ids=["service direct", "passerelle NGINX"])
def test_internal_roles_and_the_service_account_are_refused_on_every_customer_route_without_any_effect(toks, owned, base):
    for method, path in CUSTOMER_OPS:
        url = base + concrete(path, owned)
        anonymous = call(method, url)
        assert anonymous.status_code == 401, f"anonyme {method} {path} : {anonymous.status_code}"
        for role in INTERNAL:
            r = call(method, url, toks[role], **({"json": {"message": "bonjour"}} if path.endswith("/chat") else {}))
            assert r.status_code == 403, f"{role} {method} {path} : {r.status_code} (attendu 403) {r.text[:120]}"
            assert owned["cid"] not in r.text
    # aucune écriture n'a eu lieu pendant ces refus
    conv = call("GET", f"{CUSTOMER_API}/conversations/{owned['cid']}", toks["a"])
    assert conv.status_code == 200 and call("GET", f"{CUSTOMER_API}/tasks/{owned['tid']}", toks["a"]).json()["state"] == "done"
    assert call("GET", f"{CUSTOMER_API}/preferences", toks["a"]).status_code == 200


def test_a_customer_with_internal_data_requests_gets_no_internal_route_from_the_staff_assistant(toks, owned):
    assert STAFF_OPS, "le contrat doit déclarer les routes du personnel"
    for method, path in STAFF_OPS:
        r = call(method, ASSISTANT + concrete(path, owned), toks["a"], **({"json": {"message": "bonjour"}} if path.endswith("/chat") else {}))
        assert r.status_code == 403, f"client {method} {path} : {r.status_code} {r.text[:120]}"
    # l'assistant du personnel ne lit pas non plus la conversation d'un client, même pour un administrateur
    assert call("GET", f"{ASSISTANT}/v1/assistant/conversations/{owned['cid']}", toks["admin"]).status_code == 404
