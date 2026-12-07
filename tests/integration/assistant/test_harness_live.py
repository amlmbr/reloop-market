"""Harnais et routeur sur la pile RÉELLE : fournisseurs supplémentaires NOT_CONFIGURED (jamais « prêts » sans preuve), sonde refusée tant que non configuré, journal des appels au modèle local réel
(fournisseur réel, délai, jetons), reprise refusée hors état interrompu, isolation entre utilisateurs."""
import time
import uuid

import httpx
import pytest

from assistant_support import ASSISTANT, H, ask


def test_extra_providers_are_listed_with_their_policy_and_stay_not_configured_without_credentials(tokens):
    st = httpx.get(f"{ASSISTANT}/v1/assistant/status", headers=H(tokens["admin"]), timeout=30).json()
    ex = {e["name"]: e for e in st["extras"]}
    assert set(ex) == {"azure2", "openrouter"}
    assert ex["openrouter"]["state"] == "NOT_CONFIGURED" and ex["openrouter"]["allowed_data_classes"] == ["public"]            # les données internes n'y partent jamais par défaut
    assert ex["azure2"]["state"] == "NOT_CONFIGURED" and st["azure"]["state"] in ("NOT_CONFIGURED", "UNVERIFIED", "READY")
    assert not any("key" in str(v).lower() and "sk-" in str(v) for v in ex.values())                                          # aucun secret dans l'état


def test_probing_an_unconfigured_provider_is_refused_and_only_an_admin_may_ask(tokens):
    r = httpx.post(f"{ASSISTANT}/v1/assistant/providers/openrouter/probe", headers=H(tokens["admin"]), timeout=30)
    assert r.status_code == 409 and "non configuré" in r.json()["title"]
    assert httpx.post(f"{ASSISTANT}/v1/assistant/providers/nope/probe", headers=H(tokens["admin"]), timeout=30).status_code == 404
    assert httpx.post(f"{ASSISTANT}/v1/assistant/providers/openrouter/probe", headers=H(tokens["analyst"]), timeout=30).status_code == 403


def test_resume_is_refused_unless_the_task_is_interrupted_and_belongs_to_the_caller(tokens):
    t = ask(tokens["admin"], "Bonjour")
    assert t["state"] in ("done", "partial")
    own = httpx.post(f"{ASSISTANT}/v1/assistant/tasks/{t['task_id'] if 'task_id' in t else t['id']}/resume", headers=H(tokens["admin"]), timeout=30)
    assert own.status_code == 409 and own.json()["code"] == "TASK_NOT_INTERRUPTED"
    other = httpx.post(f"{ASSISTANT}/v1/assistant/tasks/{t['task_id'] if 'task_id' in t else t['id']}/resume", headers=H(tokens["analyst"]), timeout=30)
    assert other.status_code == 404
    assert httpx.post(f"{ASSISTANT}/v1/assistant/tasks/{uuid.uuid4()}/resume", headers=H(tokens["admin"]), timeout=30).status_code == 404


def test_a_real_model_call_is_journalled_with_the_real_provider_latency_and_tokens(tokens, llama_ready):
    before = httpx.get(f"{ASSISTANT}/v1/assistant/observability/llm?hours=1", headers=H(tokens["admin"]), timeout=30).json()
    t = ask(tokens["admin"], "Explique en une phrase le rôle d'un entrepôt dans ReLoop.")
    assert t["state"] in ("done", "partial") and t["result"]["usage"]["steps"] >= 1
    assert t["result"]["route"]["data_class"] == "internal"                                                                    # la classe de données du public personnel est transmise au routeur
    after = httpx.get(f"{ASSISTANT}/v1/assistant/observability/llm?hours=1", headers=H(tokens["admin"]), timeout=30).json()
    def calls(d):
        return sum(c["calls"] for c in d["calls"] if c["provider"] == "local" and c["outcome"] == "ok")
    assert calls(after) > calls(before)
    row = next(c for c in after["calls"] if c["provider"] == "local" and c["outcome"] == "ok")
    assert row["max_latency_ms"] > 0 and row["tokens_in"] > 0 and row["tokens_out"] > 0 and row["cached_tokens"] == 0          # Ollama ne rapporte pas de cache : 0 mesuré, pas inventé
    assert any(x["state"] in ("done", "partial") for x in after["tasks"])
    assert httpx.get(f"{ASSISTANT}/v1/assistant/observability/llm", headers=H(tokens["sales"]), timeout=30).status_code == 403
    assert httpx.get(f"{ASSISTANT}/v1/assistant/observability/llm?hours=0", headers=H(tokens["admin"]), timeout=30).status_code == 422


def test_a_documentary_answer_is_served_from_the_cache_the_second_time_for_the_same_user_only(tokens, llama_ready):
    q = f"Que faire après un contrôle non conforme ? (dossier {uuid.uuid4().hex[:6]})"        # formulation unique : une passe précédente (cache de 10 min) ne fausse pas le test
    first = ask(tokens["logistics"], q)
    assert first["state"] == "done" and first["result"].get("mode") != "cached"
    second = ask(tokens["logistics"], q)
    if any(s.get("document_id") for s in first["result"].get("sources", [])):
        assert second["result"]["mode"] == "cached" and second["result"]["text"] == first["result"]["text"]
        other = ask(tokens["admin"], q)
        assert other["result"].get("mode") != "cached"                                                                          # un autre utilisateur ne reçoit jamais cette entrée


def test_explicit_preferences_are_per_user_per_audience_validated_deletable_and_used_as_report_default(tokens):
    P = f"{ASSISTANT}/v1/assistant/preferences"
    CP = f"{ASSISTANT}/v1/customer-assistant/preferences"
    a, an = tokens["admin"], tokens["analyst"]
    httpx.delete(P, headers=H(a), timeout=30)
    try:
        _preferences_scenario(tokens, P, CP, a, an)
    finally:
        httpx.delete(P, headers=H(a), timeout=30)                                                                              # l'état de l'utilisateur de recette est toujours remis à zéro
        httpx.delete(CP, headers=H(tokens["customer"]), timeout=30)


def _preferences_scenario(tokens, P, CP, a, an):
    assert httpx.put(P, json={"key": "report_period", "value": "forever"}, headers=H(a), timeout=30).status_code == 422
    assert httpx.put(P, json={"key": "report_period", "value": "30d"}, headers=H(a), timeout=30).json()["preferences"] == {"report_period": "30d"}
    assert httpx.get(P, headers=H(an), timeout=30).json()["preferences"] == {}                                                 # propre à l'utilisateur
    assert httpx.get(P, headers=H(tokens["customer"]), timeout=30).status_code == 403
    assert httpx.get(CP, headers=H(a), timeout=30).status_code == 403
    assert httpx.put(CP, json={"key": "language", "value": "fr"}, headers=H(tokens["customer"]), timeout=30).status_code == 200
    assert httpx.get(P, headers=H(a), timeout=30).json()["preferences"] == {"report_period": "30d"}                           # le public client n'a pas touché l'espace personnel
    rep = httpx.post(f"{ASSISTANT}/v1/assistant/reports", json={"kind": "on_demand"}, headers=H(a), timeout=120)               # aucune période : la préférence explicite sert
    assert rep.status_code in (200, 201) and "30 derniers jours" in rep.json()["period"]["label"]
    assert httpx.delete(f"{P}?key=report_period", headers=H(a), timeout=30).json()["deleted"] == 1
    assert httpx.post(f"{ASSISTANT}/v1/assistant/reports", json={"kind": "on_demand"}, headers=H(a), timeout=30).status_code == 422
    httpx.delete(CP, headers=H(tokens["customer"]), timeout=30)
