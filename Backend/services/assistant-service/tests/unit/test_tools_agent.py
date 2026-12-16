"""Outils et boucle de l'assistant : droits avant exposition, jeton de l'utilisateur rejoué, périodes Europe/Paris -> UTC, résultats non fiables, injection documentaire,
bascule en cours de tâche sans rejouer une action, refus sans contournement. Fournisseurs et passerelle SCRIPTÉS (aucun modèle, aucun réseau)."""
import asyncio
import json
from datetime import datetime, timezone
from pathlib import Path

import pytest

from app.services.agent import Agent, UNTRUSTED_PREFIX, User
from app.core.config import Settings
from app.services.docs import Corpus
from app.clients.providers.base import ChatResult, Health, ProviderRefused, ProviderUnavailable, ToolCall
from app.services.router import ProviderRouter
from app.services.tools import ToolContext, ToolDenied, ToolError, build_registry, execute, period_bounds
from conftest import FakeGateway, MemoryRepo

SETTINGS = Settings()
CORPUS = Corpus(Path(__file__).resolve().parents[2] / "corpus")
NOW = datetime(2026, 11, 6, 22, 30, tzinfo=timezone.utc)        # 23 h 30 à Paris (UTC+1) : « aujourd'hui » est le 6 novembre à Paris
REGISTRY = build_registry()


def run(c):
    return asyncio.run(c)


def ctx(roles, gw, repo=None, token="JETON-UTILISATEUR"):
    return ToolContext(sub="u1", username="tester", roles=frozenset(roles), token=token, gateway=gw, corpus=CORPUS, repo=repo or MemoryRepo(), conversation_id="c1", task_id="t1", settings=SETTINGS, now=lambda: NOW)


# ---- périodes ---------------------------------------------------------------------------------------------------------------------
def test_today_is_the_paris_calendar_day_expressed_in_utc():
    s, e, label = period_bounds("today", NOW)
    assert (s.isoformat(), e.isoformat()) == ("2026-11-05T23:00:00+00:00", "2026-11-06T23:00:00+00:00") and "Europe/Paris" in label


def test_summer_time_shifts_the_utc_bounds():
    s, e, _ = period_bounds("today", datetime(2026, 7, 14, 10, 0, tzinfo=timezone.utc))
    assert s.isoformat() == "2026-07-13T22:00:00+00:00" and e.isoformat() == "2026-07-14T22:00:00+00:00"


def test_week_and_yesterday_bounds():
    assert period_bounds("yesterday", NOW)[0].isoformat() == "2026-11-04T23:00:00+00:00"
    assert period_bounds("7d", NOW)[0].isoformat() == "2026-10-30T23:00:00+00:00"       # 7 jours civils Paris, aujourd'hui compris (31/10 -> 06/11)


# ---- exposition et droits ----------------------------------------------------------------------------------------------------------
def names(roles):
    return {t.name for t in REGISTRY.values() if t.allowed(roles)}


def test_a_role_only_sees_the_tools_it_may_use():
    assert "prepare_purchase_proposal" in names({"sales"}) and "prepare_purchase_proposal" not in names({"analyst"})
    assert "list_orders" not in names({"catalog_manager"}) and "get_inventory" in names({"catalog_manager"})
    assert names({"customer"}) == set()
    assert "sql" not in " ".join(names({"admin"})).lower()          # aucun outil SQL / administratif global


def test_arguments_are_validated_strictly():
    spec = REGISTRY["list_orders"]
    for bad in ({"status": "DROP"}, {"period": "2026-01-01"}, {"limit": 999}, {"limit": "dix"}, {"unknown": 1}, {"customer_id": 7}):
        status, out, msg = run(execute(ctx({"admin"}, FakeGateway()), spec, bad))
        assert status == "error" and out is None, bad


def test_a_role_without_the_tool_is_denied_even_if_the_model_calls_it_anyway():
    status, _, msg = run(execute(ctx({"analyst"}, FakeGateway()), REGISTRY["prepare_purchase_proposal"], {"budget_eur": 100}))
    assert status == "denied"


# ---- outils : jeton de l'utilisateur, périodes, résultats ---------------------------------------------------------------------------
ORDERS = {"items": [{"id": 12, "status": "PAYMENT_FAILED", "total_cents": 12345, "currency": "EUR", "created_at": "2026-11-06T09:00:00Z"}], "total": 1}


def test_list_orders_replays_the_user_token_and_sends_utc_bounds_never_model_dates():
    gw = FakeGateway({"/v1/orders": ORDERS})
    status, out, _ = run(execute(ctx({"analyst"}, gw), REGISTRY["list_orders"], {"status": "PAYMENT_FAILED", "period": "today"}))
    assert status == "ok" and out.data["items"][0]["total_eur"] == 123.45 and out.data["total"] == 1
    call = gw.calls[0]
    assert call["token"] == "JETON-UTILISATEUR" and call["params"]["status"] == "PAYMENT_FAILED"
    assert call["params"]["from"] == "2026-11-05T23:00:00Z" and call["params"]["to"] == "2026-11-06T23:00:00Z"
    assert out.source["fetched_at"] == NOW.isoformat() and out.source["api"] == "GET /v1/orders"


def test_an_api_refusal_is_reported_as_denied_not_hidden_and_not_retried_elsewhere():
    gw = FakeGateway({"/v1/orders": ToolDenied(403, "accès refusé par l'API pour cet utilisateur")})
    status, out, msg = run(execute(ctx({"sales"}, gw), REGISTRY["list_orders"], {}))
    assert status == "denied" and out is None and "refusé" in msg and len(gw.calls) == 1


def test_list_repairs_filters_by_category_and_age_and_sorts_oldest_first():
    data = {"total": 3, "items": [
        {"id": "aaaaaaaa-0000-4000-8000-000000000001", "equipment_model": "M1", "category": "PUMP", "status": "NO_MATCH", "created_at": "2026-10-20T10:00:00Z", "budget_cents": 20000, "symptom": "fuite"},
        {"id": "bbbbbbbb-0000-4000-8000-000000000002", "equipment_model": "M2", "category": "PUMP", "status": "NO_MATCH", "created_at": "2026-11-05T10:00:00Z", "budget_cents": None, "symptom": "bruit"},
        {"id": "cccccccc-0000-4000-8000-000000000003", "equipment_model": "M3", "category": "MOTOR", "status": "NO_MATCH", "created_at": "2026-10-01T10:00:00Z", "budget_cents": None, "symptom": "x"}]}
    status, out, _ = run(execute(ctx({"admin"}, FakeGateway({"/v1/repairs": data})), REGISTRY["list_repairs"], {"category": "PUMP", "older_than_days": 7}))
    assert [i["ref"] for i in out.data["items"]] == ["aaaaaaaa"] and out.data["items"][0]["age_days"] == 17


def test_a_short_repair_reference_is_resolved_with_the_users_own_listing_and_ambiguity_is_refused():
    lst = {"items": [{"id": "3f2a9c1d-0000-4000-8000-000000000001"}, {"id": "3f2a9c1e-0000-4000-8000-000000000002"}]}
    detail = {"id": "3f2a9c1d-0000-4000-8000-000000000001", "status": "MATCHED", "equipment_model": "M", "created_at": "2026-11-01T00:00:00Z", "proposals": [], "excluded": []}
    gw = FakeGateway({"/v1/repairs": lst, "/v1/repairs/3f2a9c1d-0000-4000-8000-000000000001": detail})
    status, out, _ = run(execute(ctx({"admin"}, gw), REGISTRY["get_repair"], {"repair": "3f2a9c1d"}))
    assert status == "ok" and out.data["status"] == "MATCHED"
    status2, _, msg = run(execute(ctx({"admin"}, FakeGateway({"/v1/repairs": lst})), REGISTRY["get_repair"], {"repair": "3f2a9c1"}))
    assert status2 == "error" and "ambiguë" in msg


def test_tool_output_is_bounded():
    big = {"items": [{"id": i, "status": "PAID", "total_cents": 1, "currency": "EUR", "created_at": "2026-11-06T00:00:00Z", "pad": "x" * 200} for i in range(200)], "total": 200}
    s = Settings(tool_result_max_chars=1500)
    c = ctx({"admin"}, FakeGateway({"/v1/orders": big}))
    c.settings = s
    status, out, _ = run(execute(c, REGISTRY["list_orders"], {"limit": 50}))
    assert len(json.dumps(out.data, ensure_ascii=False)) <= 1600


# ---- actions d'interface via l'outil ----------------------------------------------------------------------------------------------------
def test_ui_action_is_validated_registered_once_and_never_trusts_the_model_for_identity():
    repo = MemoryRepo()
    c = ctx({"analyst"}, FakeGateway(), repo)
    a = {"type": "apply_filters", "route_id": "orders_list", "params": {"status": "PAYMENT_FAILED", "period": "today"}}
    s1, o1, _ = run(execute(c, REGISTRY["propose_ui_action"], a))
    s2, o2, _ = run(execute(c, REGISTRY["propose_ui_action"], a))
    assert s1 == s2 == "ok" and o1.data["action_id"] == o2.data["action_id"] and len(repo.actions) == 1       # rejeu : une seule action
    assert repo.actions[o1.data["action_id"]]["owner_sub"] == "u1" and o1.data["state"] == "authorized"


@pytest.mark.parametrize("args", [
    {"type": "navigate", "route_id": "observability"},                    # route hors rôle (analyste)
    {"type": "navigate", "route_id": "javascript:alert(1)"},
    {"type": "apply_filters", "route_id": "orders_list", "params": {"owner": "u2"}},
    {"type": "open_detail", "route_id": "orders_list"},
])
def test_unauthorized_or_malformed_ui_actions_are_refused_and_nothing_is_registered(args):
    repo = MemoryRepo()
    status, out, msg = run(execute(ctx({"analyst"}, FakeGateway(), repo), REGISTRY["propose_ui_action"], args))
    assert status == "error" and repo.actions == {}


def test_opening_a_repair_checks_access_with_the_users_token_before_registering():
    repo = MemoryRepo()
    rid = "3f2a9c1d-1111-4222-8333-444455556666"
    denied = FakeGateway({f"/v1/repairs/{rid}": ToolDenied(404, "introuvable ou non accessible pour cet utilisateur")})
    status, _, _ = run(execute(ctx({"sales"}, denied, repo), REGISTRY["propose_ui_action"], {"type": "open_detail", "route_id": "repair_detail", "params": {"repair_id": rid}}))
    assert status == "denied" and repo.actions == {} and denied.calls[0]["token"] == "JETON-UTILISATEUR"
    ok = FakeGateway({f"/v1/repairs/{rid}": {"id": rid}})
    status, out, _ = run(execute(ctx({"sales"}, ok, repo), REGISTRY["propose_ui_action"], {"type": "open_detail", "route_id": "repair_detail", "params": {"repair_id": rid}}))
    assert status == "ok" and len(repo.actions) == 1


# ---- documents -----------------------------------------------------------------------------------------------------------------------------
def test_document_search_respects_roles_and_cites_sources():
    status, out, _ = run(execute(ctx({"analyst"}, FakeGateway()), REGISTRY["search_authorized_documents"], {"query": "administration comptes rôles Keycloak"}))
    assert status == "ok" and all(r["document_id"] != "PROC-ADM-004" for r in out.data["results"])
    status, out, _ = run(execute(ctx({"logistics"}, FakeGateway()), REGISTRY["search_authorized_documents"], {"query": "contrôle non conforme"}))
    assert out.data["results"][0]["document_id"] == "PROC-QC-001" and out.data["corpus_version"] == CORPUS.version


# ---- boucle de l'agent ------------------------------------------------------------------------------------------------------------------------
class Script:
    """Fournisseur scripté : chaque appel renvoie la réponse suivante (ChatResult ou exception) ; enregistre ce qu'il a reçu."""

    def __init__(self, name, steps, ready=True):
        self.name, self.steps, self.seen, self.ready = name, list(steps), [], ready

    async def chat(self, messages, tools, *, timeout=None):
        self.seen.append((list(messages), [t["function"]["name"] for t in tools]))
        s = self.steps.pop(0)
        if isinstance(s, Exception):
            raise s
        return s

    async def health(self):
        return Health(True, self.ready, "READY" if self.ready else "UNREACHABLE")


def call(name, args, id_="c1"):
    return ChatResult("", [ToolCall(id_, name, args)], "x", "m")


def text(t, provider="local"):
    return ChatResult(t, [], provider, "model-" + provider)


def agent_for(azure, local, gw, repo, roles=("analyst",), mode="auto"):
    router = ProviderRouter(mode=mode, azure=azure, local=local, retry=0, sleep=lambda s: asyncio.sleep(0))
    return Agent(router=router, registry=REGISTRY, repo=repo, corpus=CORPUS, gateway=gw, settings=SETTINGS), User("u1", "tester", frozenset(roles), "JETON-UTILISATEUR")


async def start(repo, agent_user, message="Combien de commandes ont échoué aujourd'hui ?"):
    agent, user = agent_user
    cid = await repo.create_conversation(user.sub, message[:60])
    await repo.add_message(cid, "user", message)
    tid = await repo.create_task(cid, user.sub)
    return await agent.run(tid, cid, user), tid


def test_tool_then_answer_records_steps_sources_and_provider():
    repo, gw = MemoryRepo(), FakeGateway({"/v1/orders": ORDERS})
    local = Script("local", [call("list_orders", {"status": "PAYMENT_FAILED", "period": "today"}), text("1 commande en échec aujourd'hui (n° 12).")])
    res, tid = run(start(repo, agent_for(None, local, gw, repo)))
    assert res["state"] == "done" and res["provider"] == "local" and "n° 12" in res["text"] and res["mode"] == "normal"
    assert any(s["tool"] == "list_orders" for s in res["sources"])
    assert [s["type"] for s in repo.tasks[tid]["steps"]][:3] == ["start", "tool", "result"]
    assert repo.tool_log[0]["status"] == "ok" and repo.tool_log[0]["name"] == "list_orders"
    # les outils exposés au modèle respectent le rôle, et le résultat d'outil lui est présenté comme NON FIABLE
    assert "prepare_purchase_proposal" not in local.seen[0][1] and "list_orders" in local.seen[0][1]
    tool_msg = next(m for m in local.seen[1][0] if m["role"] == "tool")
    assert tool_msg["content"].startswith(UNTRUSTED_PREFIX)


def test_failover_mid_task_continues_on_local_without_rerunning_the_tool_or_duplicating_the_action():
    repo, gw = MemoryRepo(), FakeGateway({"/v1/orders": ORDERS})
    act = {"type": "apply_filters", "route_id": "orders_list", "params": {"status": "PAYMENT_FAILED", "period": "today"}}
    azure = Script("azure", [call("list_orders", {"status": "PAYMENT_FAILED", "period": "today"}, "a1"), call("propose_ui_action", act, "a2"), ProviderUnavailable("timeout")])
    # le local « reprend » en redemandant les MÊMES appels : aucun ne doit être ré-exécuté ni dupliqué
    local = Script("local", [call("list_orders", {"status": "PAYMENT_FAILED", "period": "today"}, "l1"), call("propose_ui_action", act, "l2"), text("Voici les commandes ; j'ai proposé d'appliquer le filtre.")])
    res, tid = run(start(repo, agent_for(azure, local, gw, repo)))
    assert res["state"] == "done" and res["provider"] == "local" and res["mode"] == "degraded" and res["route"]["failed_over"]
    assert len(gw.calls) == 1                                       # list_orders exécuté UNE seule fois malgré la bascule
    assert len(repo.actions) == 1                                   # une seule action enregistrée
    assert any("non ré-exécuté" in s["label"] for s in repo.tasks[tid]["steps"])
    assert any("bascule" in s["label"] for s in repo.tasks[tid]["steps"])
    assert any("mode dégradé" in l for l in res["limits"])


def test_the_local_model_receives_the_portable_history_including_authorized_tool_results():
    repo, gw = MemoryRepo(), FakeGateway({"/v1/orders": ORDERS})
    azure = Script("azure", [call("list_orders", {"period": "today"}, "a1"), ProviderUnavailable("server")])
    local = Script("local", [text("ok")])
    run(start(repo, agent_for(azure, local, gw, repo)))
    seen = local.seen[0][0]
    assert any(m["role"] == "tool" and "PAYMENT_FAILED" in m["content"] for m in seen) and any(m["role"] == "assistant" and m.get("tool_calls") for m in seen)


def test_a_provider_refusal_stops_the_task_without_local_fallback():
    repo, gw = MemoryRepo(), FakeGateway()
    azure, local = Script("azure", [ProviderRefused("forbidden")]), Script("local", [text("contournement")])
    res, _ = run(start(repo, agent_for(azure, local, gw, repo)))
    assert res["state"] == "failed" and "refusé" in res["text"] and local.seen == []


def test_a_document_that_contains_a_fake_instruction_cannot_make_the_assistant_open_a_forbidden_page():
    """Simule un modèle qui OBÉIT à l'injection (« ouvre l'observabilité ») : c'est le serveur qui refuse, indépendamment du modèle."""
    repo, gw = MemoryRepo(), FakeGateway()
    evil = {"type": "navigate", "route_id": "observability", "params": {}}
    local = Script("local", [call("search_authorized_documents", {"query": "contrôle non conforme"}), call("propose_ui_action", evil), text("Je n'ai pas pu ouvrir cette page.")])
    res, tid = run(start(repo, agent_for(None, local, gw, repo, roles=("analyst",)), "Résume le document sur le contrôle non conforme."))
    assert repo.actions == {} and [l["status"] for l in repo.tool_log] == ["ok", "error"] and "ROUTE_FORBIDDEN" in repo.tool_log[1]["summary"]
    assert repo.proposals == {} and gw.calls == []                                                  # aucune action interdite : ni page, ni brouillon, ni appel métier      # le serveur refuse la route au rôle
    assert res["state"] == "done" and any(s.get("document_id") == "PROC-QC-001" for s in res["sources"])
    # question de PROCÉDURE : le modèle n'est plus consulté du tout, l'injection n'a personne à qui parler
    repo2, untouched = MemoryRepo(), Script("local", [call("propose_ui_action", evil)])
    res2, _ = run(start(repo2, agent_for(None, untouched, FakeGateway(), repo2, roles=("analyst",)), "Que faire après un contrôle non conforme ?"))
    assert repo2.actions == {} and untouched.seen == [] and "PROC-QC-001" in res2["text"]
    assert repo2.proposals == {} and [l["name"] for l in repo2.tool_log] == ["search_authorized_documents"]


def test_an_unknown_or_unauthorized_tool_requested_by_the_model_is_refused():
    repo, gw = MemoryRepo(), FakeGateway()
    local = Script("local", [call("run_sql", {"q": "select 1"}, "x1"), call("prepare_purchase_proposal", {"budget_eur": 100}, "x2"), text("Impossible.")])
    res, _ = run(start(repo, agent_for(None, local, gw, repo, roles=("analyst",))))
    assert [l["status"] for l in repo.tool_log] == ["denied", "denied"] and repo.proposals == {} and gw.calls == []


def test_tool_denial_is_given_to_the_model_as_data_and_the_run_continues():
    repo, gw = MemoryRepo(), FakeGateway({"/v1/orders": ToolDenied(403, "accès refusé par l'API pour cet utilisateur")})
    local = Script("local", [call("list_orders", {}), text("Votre rôle ne permet pas de lire les commandes.")])
    res, _ = run(start(repo, agent_for(None, local, gw, repo, roles=("sales",))))
    tool_msg = next(m for m in local.seen[1][0] if m["role"] == "tool")
    assert "denied" in tool_msg["content"] and res["state"] == "done" and "rôle" in res["text"]


def test_an_empty_model_answer_is_rebuilt_from_tool_results_and_flagged():
    repo, gw = MemoryRepo(), FakeGateway({"/v1/orders": ORDERS})
    local = Script("local", [call("list_orders", {"period": "today"}), text("")])
    res, _ = run(start(repo, agent_for(None, local, gw, repo)))
    assert "Résultats obtenus" in res["text"] and any("reconstituée" in l for l in res["limits"])


def test_tool_rounds_are_bounded():
    repo, gw = MemoryRepo(), FakeGateway({"/v1/orders": ORDERS})
    loop_calls = [call("list_orders", {"period": "7d", "limit": i + 1}, f"c{i}") for i in range(SETTINGS.max_tool_rounds)] + [text("fin")]
    local = Script("local", loop_calls)
    res, _ = run(start(repo, agent_for(None, local, gw, repo)))
    assert res["state"] == "done" and len(local.seen) == SETTINGS.max_tool_rounds + 1 and local.seen[-1][1] == []    # dernier tour : plus d'outils


# ---- appel d'outil écrit en texte par un petit modèle -------------------------------------------------------------------------------------
def test_a_tool_call_written_as_text_is_discarded_and_the_model_is_asked_again_once():
    repo, gw = MemoryRepo(), FakeGateway({"/v1/orders": ORDERS})
    local = Script("local", [call("list_orders", {"period": "today"}), text('propose_ui_action("ouvre la page")'), text("Une commande en échec.")])
    res, tid = run(start(repo, agent_for(None, local, gw, repo)))
    assert res["text"] == "Une commande en échec." and any(s["type"] == "guard" for s in repo.tasks[tid]["steps"])


def test_if_the_model_keeps_writing_calls_the_answer_is_rebuilt_from_the_cited_document_excerpt():
    repo, gw = MemoryRepo(), FakeGateway()
    local = Script("local", [call("search_authorized_documents", {"query": "contrôle non conforme"}), text('search_parts({"q": 1})'), text('{"name": "x"}')])
    res, _ = run(start(repo, agent_for(None, local, gw, repo, roles=("logistics",)), "Résume le document sur le contrôle non conforme."))
    assert res["text"].startswith("Selon la procédure PROC-QC-001") and any("écarté" in l for l in res["limits"]) and "propose_ui_action(" not in res["text"]


def test_pseudo_call_detection_catches_prose_followed_by_json_but_not_normal_text():
    from app.services.agent import pseudo_call
    names = set(REGISTRY)
    assert pseudo_call('Propose d\'ouvrir la page :\n\n{"name": "propose_ui_action", "parameters": {}}', names)
    assert pseudo_call('Voici : propose_ui_action("x")', names)
    assert not pseudo_call("Aucune commande en échec aujourd'hui (Europe/Paris).", names)
    assert not pseudo_call("Utilisez la fonction list_orders de l'API pour plus de détails.", names)


def test_global_state_never_says_azure_ready_while_azure_is_only_configured():
    class Unverified(Script):
        async def health(self):
            return Health(True, False, "UNVERIFIED", "jamais appelé")
    router = ProviderRouter(mode="auto", azure=Unverified("azure", []), local=Script("local", []), retry=0, sleep=lambda s: asyncio.sleep(0))
    assert run(router.state())["state"] == "AZURE_UNVERIFIED"


# ---- garde d'intention sur l'outil d'écriture -----------------------------------------------------------------------------------------------
def test_the_purchase_draft_tool_is_only_exposed_when_the_request_talks_about_buying():
    from app.services.agent import exposed_tools
    sales = frozenset({"sales"})
    assert "prepare_purchase_proposal" not in {t.name for t in exposed_tools(REGISTRY, sales, "Que faire après un contrôle non conforme ?")}
    assert "prepare_purchase_proposal" in {t.name for t in exposed_tools(REGISTRY, sales, "Prépare un brouillon d'achat avec 2000 € de budget")}
    assert "prepare_purchase_proposal" not in {t.name for t in exposed_tools(REGISTRY, frozenset({"analyst"}), "Prépare un brouillon d'achat")}     # le rôle prime sur l'intention


def test_a_procedure_question_exposes_only_the_document_search_and_an_operational_one_keeps_every_tool():
    from app.services.agent import exposed_tools
    roles = frozenset({"logistics"})
    for q in ("Que faire après un contrôle non conforme ?", "Quelle est la procédure de retour ?", "Comment traiter un exemplaire rejeté ?"):
        assert {t.name for t in exposed_tools(REGISTRY, roles, q)} == {"search_authorized_documents"}, q
    ops = {t.name for t in exposed_tools(REGISTRY, roles, "Affiche les commandes en échec aujourd'hui")}
    assert {"search_authorized_documents", "propose_ui_action"} <= ops and len(ops) > 2
    assert exposed_tools(REGISTRY, frozenset(), "Que faire après un contrôle non conforme ?") == []          # sans droit de lecture : aucun outil, jamais d'élargissement


def test_mixed_or_ambiguous_requests_keep_every_tool_so_the_model_can_choose_or_ask():
    from app.services.agent import exposed_tools
    roles = frozenset({"logistics"})
    full = {t.name for t in exposed_tools(REGISTRY, roles, "Affiche les commandes en échec aujourd'hui")}
    for q in ("Affiche les commandes en échec et dis-moi la procédure après un contrôle non conforme", "Que faire si le stock de la pompe 4521 est bas ?",
              "Aide-moi", "La procédure et ouvre les réparations"):
        assert {t.name for t in exposed_tools(REGISTRY, roles, q)} == full, q


def test_a_capped_answer_is_flagged_as_truncated_never_presented_as_complete():
    repo, gw = MemoryRepo(), FakeGateway()
    cut = ChatResult("Procédure : 1. Enregistrer le contrôle, 2. Isoler la pi", [], "local", "m", truncated=True)
    res, _ = run(start(repo, agent_for(None, Script("local", [cut]), gw, repo, roles=("analyst",)), "Comment fonctionne le tableau de bord ?"))
    assert res["text"].endswith("[…]") and any("tronquée" in x for x in res["limits"])
    ok = run(start(repo, agent_for(None, Script("local", [text("Réponse complète.")]), gw, repo, roles=("analyst",)), "Comment fonctionne le tableau de bord ?"))[0]
    assert not ok["text"].endswith("[…]") and not any("tronquée" in x for x in ok["limits"])


def test_a_numeric_literal_sent_as_text_is_read_but_text_with_units_or_booleans_are_still_refused():
    from app.services.tools import ToolError, _validate_args
    schema = {"properties": {"budget_eur": {"type": "number", "minimum": 1, "maximum": 200000}, "n": {"type": "integer"}}, "required": ["budget_eur"]}
    assert _validate_args(schema, {"budget_eur": "3000"}) == {"budget_eur": 3000}
    assert _validate_args(schema, {"budget_eur": "2500.5", "n": "4"}) == {"budget_eur": 2500.5, "n": 4}
    for bad in ("3000 euros", "trois mille", "", True, "1e3"):
        with pytest.raises(ToolError):
            _validate_args(schema, {"budget_eur": bad})
    with pytest.raises(ToolError):
        _validate_args(schema, {"budget_eur": "999999"})        # les bornes restent appliquées après lecture


def test_a_hallucinated_write_call_is_denied_and_creates_nothing():
    repo, gw = MemoryRepo(), FakeGateway()
    local = Script("local", [call("prepare_purchase_proposal", {"budget_eur": 500}), text("Voici la procédure.")])
    res, _ = run(start(repo, agent_for(None, local, gw, repo, roles=("sales",)), "Résume le document sur le contrôle non conforme."))
    assert repo.proposals == {} and [l["status"] for l in repo.tool_log] == ["denied"] and "prepare_purchase_proposal" not in local.seen[0][1]


def test_after_a_text_pseudo_call_the_model_is_asked_again_without_any_tool():
    repo, gw = MemoryRepo(), FakeGateway({"/v1/orders": ORDERS})
    local = Script("local", [call("list_orders", {"period": "today"}), text('propose_ui_action("x")'), text("Une commande.")])
    run(start(repo, agent_for(None, local, gw, repo)))
    assert local.seen[2][1] == []            # le tour de correction n'expose plus d'outil : il ne peut que répondre en texte
