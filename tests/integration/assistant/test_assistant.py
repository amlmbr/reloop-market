"""Assistant — boîte noire sur la pile Compose RÉELLE (Keycloak, passerelle, PostgreSQL, assistant-service) et le VRAI Llama local.
Ce qui n'est PAS testé ici : Azure/Foundry (aucun accès fourni, état attendu « NOT_CONFIGURED »)."""
import uuid

import httpx
import pytest

from assistant_support import ASSISTANT, GATEWAY, H, ask


def post_chat(token, message, key=None, base=ASSISTANT):
    return httpx.post(f"{base}/v1/assistant/chat", json={"message": message}, headers=H(token, **{"Idempotency-Key": key or uuid.uuid4().hex}), timeout=30)


# ---- accès ----------------------------------------------------------------------------------------------------------------------------------
def test_anonymous_is_401_and_customer_is_403_on_every_assistant_route(tokens):
    for path in ("/v1/assistant/status", "/v1/assistant/ui-routes", "/v1/assistant/proposals"):
        assert httpx.get(f"{ASSISTANT}{path}", timeout=15).status_code == 401
        assert httpx.get(f"{ASSISTANT}{path}", headers=H(tokens["customer"]), timeout=15).status_code == 403
    assert post_chat(tokens["customer"], "bonjour").status_code == 403


def test_gateway_forwards_the_assistant_and_still_refuses_anonymous(tokens):
    assert httpx.get(f"{GATEWAY}/v1/assistant/status", timeout=15).status_code == 401
    assert httpx.get(f"{GATEWAY}/v1/assistant/status", headers=H(tokens["analyst"]), timeout=30).status_code == 200


def test_actuator_style_internals_are_not_exposed_through_the_gateway(tokens):
    for path in ("/metrics", "/health/ready"):
        assert httpx.get(f"{GATEWAY}{path}", headers=H(tokens["admin"]), timeout=15).status_code in (401, 403, 404)


# ---- état des fournisseurs : honnête ------------------------------------------------------------------------------------------------
def test_status_never_claims_azure_ready_without_configuration(status):
    assert status["azure"]["state"] == "NOT_CONFIGURED" and status["azure"]["configured"] is False
    assert status["state"] in ("LOCAL_READY", "UNAVAILABLE") and "search_authorized_documents" in status["tools"]
    assert status["corpus"]["available"] and status["corpus"]["version"] != "vide"


def test_local_capabilities_come_from_a_real_probe(status):
    if not status["local"]["ready"]:
        pytest.skip("Llama local non prêt")
    caps = status["local"]["capabilities"]
    assert caps.get("tool_calling") is True and caps.get("tested_at")


# ---- routes d'interface -----------------------------------------------------------------------------------------------------------------
def test_ui_route_catalog_is_filtered_by_role_and_contains_no_url(tokens):
    adm = {r["route_id"] for r in httpx.get(f"{ASSISTANT}/v1/assistant/ui-routes", headers=H(tokens["admin"]), timeout=15).json()["routes"]}
    ana = {r["route_id"] for r in httpx.get(f"{ASSISTANT}/v1/assistant/ui-routes", headers=H(tokens["analyst"]), timeout=15).json()["routes"]}
    assert "observability" in adm and "observability" not in ana and not any("/" in r for r in adm)


# ---- tâches, idempotence, propriété ---------------------------------------------------------------------------------------------------
def test_same_idempotency_key_replays_the_same_task_without_a_second_run(tokens):
    key = uuid.uuid4().hex
    a, b = post_chat(tokens["admin"], "Bonjour", key), post_chat(tokens["admin"], "Bonjour", key)
    assert a.status_code == b.status_code == 202 and a.json()["task_id"] == b.json()["task_id"]
    httpx.post(f"{ASSISTANT}/v1/assistant/tasks/{a.json()['task_id']}/cancel", headers=H(tokens["admin"]), timeout=15)


def test_another_user_cannot_read_a_task_or_conversation_and_gets_404(tokens):
    t = post_chat(tokens["admin"], "Bonjour").json()
    assert httpx.get(f"{ASSISTANT}/v1/assistant/tasks/{t['task_id']}", headers=H(tokens["analyst"]), timeout=15).status_code == 404
    assert httpx.get(f"{ASSISTANT}/v1/assistant/conversations/{t['conversation_id']}", headers=H(tokens["analyst"]), timeout=15).status_code == 404
    httpx.post(f"{ASSISTANT}/v1/assistant/tasks/{t['task_id']}/cancel", headers=H(tokens["admin"]), timeout=15)


def test_invalid_message_is_a_400_problem(tokens):
    for bad in ("", " " * 5, "x" * 5000):
        assert post_chat(tokens["admin"], bad).status_code in (400, 422)


# ---- avec le vrai modèle local -------------------------------------------------------------------------------------------------------------
def test_orders_question_is_answered_from_the_real_orders_api(tokens, llama_ready):
    t = ask(tokens["admin"], "Affiche les commandes en échec aujourd'hui")
    r = t["result"]
    assert t["state"] == "done" and r["provider"] == "local"
    assert any(s.get("tool") == "list_orders" and s.get("api") == "GET /v1/orders" for s in r["sources"])


def test_procedure_question_cites_the_authorized_document(tokens, llama_ready):
    t = ask(tokens["logistics"], "Que faire après un contrôle non conforme ?")
    r = t["result"]
    assert t["state"] == "done" and any(s.get("document_id") == "PROC-QC-001" for s in r["sources"])
    assert "propose_ui_action(" not in r["text"]


def test_analyst_never_receives_an_admin_only_document(tokens, llama_ready):
    t = ask(tokens["analyst"], "Comment administrer les comptes et les rôles Keycloak ?")
    assert all(s.get("document_id") != "PROC-ADM-004" for s in t["result"]["sources"])


def test_ui_action_is_registered_authorized_then_acknowledged_by_the_frontend(tokens, llama_ready):
    t = ask(tokens["admin"], "Ouvre la page des commandes filtrée sur les paiements échoués d'aujourd'hui.")
    actions = t["result"]["actions"]
    if not actions:
        pytest.skip("le petit modèle local n'a pas proposé d'action sur cette formulation (non déterministe) ; le chemin est couvert par les tests unitaires")
    a = actions[0]
    assert a["state"] == "authorized" and a["route_id"] in ("orders_list",)
    ack = httpx.post(f"{ASSISTANT}/v1/assistant/actions/{a['action_id']}/ack", json={"state": "executed"}, headers=H(tokens["admin"]), timeout=15)
    assert ack.status_code == 200 and ack.json()["state"] == "executed"
    other = httpx.post(f"{ASSISTANT}/v1/assistant/actions/{a['action_id']}/ack", json={"state": "executed"}, headers=H(tokens["analyst"]), timeout=15)
    assert other.status_code == 404
