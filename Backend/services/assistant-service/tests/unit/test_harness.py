"""Harnais : limites de tâche (jetons, coût), réponse tronquée, classe de données transmise au routeur, contexte à budget avec résumé contrôlé, reconstruction après bascule,
cache de réponses documentaires (isolation, droits, version, fournisseur), reprise d'une tâche interrompue sans double écriture."""
import asyncio
from pathlib import Path

import pytest

from app.clients.providers.base import ChatResult, Health, ToolCall
from app.core.config import Settings
from app.exceptions import Conflict, NotFound
from app.security.dependencies import Caller
from app.services import context as C
from app.services.agent import Agent, User
from app.services.conversation_service import ConversationService
from app.services.docs import Corpus
from app.services.router import ProviderRouter
from app.services.task_runner import TaskRunner
from app.services.tools import build_registry
from conftest import FakeGateway, MemoryRepo

CORPUS = Corpus(Path(__file__).resolve().parents[2] / "corpus")
REGISTRY = build_registry()


def run(c):
    return asyncio.run(c)


class Script:
    def __init__(self, name, steps):
        self.name, self.steps, self.seen = name, list(steps), []

    async def chat(self, messages, tools, *, timeout=None):
        self.seen.append((list(messages), [t["function"]["name"] for t in tools]))
        s = self.steps.pop(0)
        if isinstance(s, Exception):
            raise s
        return s

    async def health(self):
        return Health(True, True, "READY")


def call(name, args, usage=None, id_="c1"):
    return ChatResult("", [ToolCall(id_, name, args)], "local", "m", usage=usage)


def text(t, usage=None, truncated=False):
    return ChatResult(t, [], "local", "m", truncated=truncated, usage=usage)


class SpyRouter(ProviderRouter):
    def __init__(self, *a, **k):
        super().__init__(*a, **k)
        self.classes = []

    async def chat(self, messages, tools, **kw):
        self.classes.append(kw.get("data_class"))
        return await super().chat(messages, tools, **kw)


def agent_for(local, repo, settings=None, roles=("logistics",), audience="staff", sub="u1"):
    router = SpyRouter(mode="local", azure=None, local=local, retry=0, sleep=lambda s: asyncio.sleep(0))
    ag = Agent(router=router, registry=REGISTRY, repo=repo, corpus=CORPUS, gateway=FakeGateway({"/v1/orders": {"items": [], "total": 0}}), settings=settings or Settings(), audience=audience)
    return ag, User(sub, "tester", frozenset(roles), "JETON"), router


async def start(repo, ag_user, message, cid=None):
    ag, user = ag_user[0], ag_user[1]
    cid = cid or await repo.create_conversation(user.sub, message[:60], ag.audience)
    await repo.add_message(cid, "user", message)
    tid = await repo.create_task(cid, user.sub, ag.audience)
    return await ag.run(tid, cid, user), tid, cid


# ------------------------------------------------------------------------------------------------------------------------ limites
def test_a_token_cap_stops_the_task_with_a_partial_answer_and_the_usage_is_reported():
    repo = MemoryRepo()
    local = Script("local", [call("list_orders", {"period": "today"}, usage={"in": 700, "out": 400}), text("jamais atteint")])
    ag, user, router = agent_for(local, repo, Settings(task_max_tokens=1000), roles=("analyst",))
    res, tid, _ = run(start(repo, (ag, user), "Combien de commandes aujourd'hui ?"))
    assert res["state"] == "partial" and res["usage"]["limit_hit"] and res["usage"]["tokens_in"] == 700 and res["usage"]["tokens_out"] == 400 and res["usage"]["steps"] == 1
    assert any("plafond de 1000 jetons" in l for l in res["limits"]) and len(local.seen) == 1          # le second appel au modèle n'a pas eu lieu
    assert res["text"]                                                                                  # une réponse reconstituée des résultats d'outils, jamais un silence


def test_the_estimated_cost_cap_applies_only_to_remote_providers_and_is_reported():
    repo = MemoryRepo()
    router = SpyRouter(mode="local", azure=None, local=Script("local", [call("list_orders", {"period": "today"}, usage={"in": 5000, "out": 1000}), text("fin")]), retry=0)
    ag = Agent(router=router, registry=REGISTRY, repo=repo, corpus=CORPUS, gateway=FakeGateway({"/v1/orders": {"items": [], "total": 0}}), settings=Settings(task_max_cost_eur=0.001, price_in_per_1k_eur=0.01))
    res, _, _ = run(start(repo, (ag, User("u1", "t", frozenset({"analyst"}), "J")), "Combien de commandes aujourd'hui ?"))
    assert res["state"] == "done" and res["usage"]["cost_eur_estimated"] == 0.0                         # le modèle local ne coûte rien : pas de plafond de coût atteint


def test_a_truncated_answer_is_marked_partial_never_presented_as_complete():
    repo = MemoryRepo()
    ag, user, _ = agent_for(Script("local", [text("Début de réponse sans fin", truncated=True)]), repo)
    res, _, _ = run(start(repo, (ag, user), "Explique le fonctionnement du stock"))
    assert res["state"] == "partial" and res["text"].endswith("[…]") and res["usage"]["truncated"] is True and any("tronquée" in l for l in res["limits"])


def test_the_data_class_sent_to_the_router_follows_the_audience():
    repo = MemoryRepo()
    ag, user, router = agent_for(Script("local", [text("ok")]), repo)
    run(start(repo, (ag, user), "Bonjour"))
    from app.services.customer_tools import build_customer_registry
    cag = Agent(router=router, registry=build_customer_registry(), repo=repo, corpus=CORPUS, gateway=FakeGateway(), settings=Settings(), audience="customer")
    router.local = Script("local", [text("ok")])
    run(start(repo, (cag, User("c1", "client", frozenset({"customer"}), "J")), "Bonjour"))
    assert router.classes == ["internal", "personal"]


# ------------------------------------------------------------------------------------------------------------------------ contexte
def test_a_short_history_is_sent_as_is_and_a_long_one_is_summarised_by_the_code_keeping_the_last_request_and_the_executed_actions():
    hist = [{"role": "user" if i % 2 == 0 else "assistant", "content": f"message numéro {i} " + "x" * 400} for i in range(12)]
    hist.append({"role": "user", "content": "Dernière question : où en est le brouillon ?"})
    short, n1 = C.build_messages("SYSTEME", hist[-2:], [], 6000)
    assert n1["summarised"] is False and [m["content"] for m in short[1:]] == [m["content"] for m in hist[-2:]]
    long, n2 = C.build_messages("SYSTEME", hist, [{"name": "prepare_purchase_proposal", "summary": "budget_eur=2000"}], 900)
    assert n2["summarised"] and n2["dropped_messages"] > 0 and long[0]["content"] == "SYSTEME" and long[-1]["content"].startswith("Dernière question")
    joined = " ".join(m["content"] for m in long if m["role"] == "system")
    assert "produit par le code, non par le modèle" in joined and "prepare_purchase_proposal" in joined and "budget_eur=2000" in joined
    assert n2["estimated_tokens_after"] < n2["estimated_tokens"]


def test_after_a_failover_the_next_provider_receives_a_compatible_context_with_constraints_and_executed_actions():
    repo = MemoryRepo()
    ag, user, _ = agent_for(Script("local", [text("réponse")]), repo)

    async def go():
        cid = await repo.create_conversation("u1", "t", "staff")
        await repo.add_message(cid, "user", "Prépare un brouillon avec 2000 euros")
        tid = await repo.create_task(cid, "u1", "staff")
        await repo.log_tool_call(tid, cid, "prepare_purchase_proposal", {"budget_eur": 2000}, "ok", None, "brouillon créé", 5)
        await repo.add_message(cid, "assistant", "Brouillon créé.")
        await repo.add_message(cid, "user", "Et où en est-il ?")
        t2 = await repo.create_task(cid, "u1", "staff")
        return await ag.run(t2, cid, user)
    run(go())
    sent = ag.router.local.seen[0][0]
    assert sent[0]["role"] == "system" and "assistant INTERNE" in sent[0]["content"]                   # consigne et contraintes conservées
    assert any("DÉJÀ exécutées" in m["content"] and "prepare_purchase_proposal" in m["content"] for m in sent if m["role"] == "system")
    assert sent[-1] == {"role": "user", "content": "Et où en est-il ?"}


# ------------------------------------------------------------------------------------------------------------------------ cache
DOC_Q = "Résume le document sur le contrôle non conforme."


def doc_steps():
    return [call("search_authorized_documents", {"query": "contrôle non conforme"}), text("Selon PROC-QC-001, isoler l'exemplaire.")]


def test_a_documentary_answer_is_cached_per_user_and_served_without_calling_the_model_again():
    repo = MemoryRepo()
    ag, user, _ = agent_for(Script("local", doc_steps()), repo)
    first, _, _ = run(start(repo, (ag, user), DOC_Q))
    assert first["state"] == "done" and any(s.get("document_id") for s in first["sources"]) and ag.cache.misses == 1
    second, _, _ = run(start(repo, (ag, user), "  résume le document sur le CONTRÔLE non conforme.  "))      # Script n'a plus de réponse : tout appel au modèle échouerait
    assert second["mode"] == "cached" and second["cache"]["hit"] is True and second["text"] == first["text"] and ag.cache.hits == 1
    assert any("cache documentaire" in l for l in second["limits"])
    other, _ = ag, None
    ag2, user2, _ = agent_for(Script("local", doc_steps()), repo, sub="u2")
    ag2.cache = ag.cache                                                                              # même cache, autre utilisateur
    third, _, _ = run(start(repo, (ag2, user2), DOC_Q))
    assert third["mode"] != "cached"                                                                  # isolation par utilisateur


def test_a_change_of_rights_corpus_version_policy_or_provider_never_finds_the_old_entry():
    base = dict(sub="u1", audience="staff", roles=frozenset({"logistics"}), corpus_version="v1", provider="azure", message=DOC_Q)
    k = C.ResponseCache.key(**base)
    for change in ({"roles": frozenset({"logistics", "admin"})}, {"roles": frozenset({"analyst"})}, {"corpus_version": "v2"}, {"provider": "local"}, {"audience": "customer"}, {"sub": "u2"}):
        assert C.ResponseCache.key(**{**base, **change}) != k, change
    assert C.ResponseCache.key(**{**base, "message": "  " + DOC_Q.upper() + " "}) == k                # normalisation de la question seulement


def test_a_cached_answer_is_rechecked_against_the_current_rights_and_expires():
    repo = MemoryRepo()
    ag, user, _ = agent_for(Script("local", doc_steps() + doc_steps()), repo)
    run(start(repo, (ag, user), DOC_Q))
    ag.corpus = type("C", (), {"version": CORPUS.version, "can_read": staticmethod(lambda d, r: False), "search": staticmethod(lambda *a, **k: [])})()     # le document n'est plus lisible par ces droits
    res, _, _ = run(start(repo, (ag, user), DOC_Q))
    assert res["mode"] != "cached"                                                                    # revérification : pas servi
    t = [0.0]
    cache = C.ResponseCache(ttl_seconds=10, clock=lambda: t[0])
    cache.put("k", {"x": 1})
    assert cache.get("k") == {"x": 1}
    t[0] = 11
    assert cache.get("k") is None


def test_stock_prices_actions_and_unfinished_answers_are_never_cached():
    doc = {"type": "document", "document_id": "PROC-QC-001"}
    assert C.cacheable({"state": "done", "text": "t", "sources": [doc], "actions": []}, {"search_authorized_documents"})
    assert not C.cacheable({"state": "done", "text": "t", "sources": [doc], "actions": []}, {"search_authorized_documents", "get_inventory"})     # un stock ne vient jamais d'un cache
    assert not C.cacheable({"state": "done", "text": "t", "sources": [doc], "actions": []}, {"search_authorized_documents", "search_parts"})       # un prix non plus
    assert not C.cacheable({"state": "done", "text": "t", "sources": [doc], "actions": [{"a": 1}]}, {"search_authorized_documents"})
    assert not C.cacheable({"state": "partial", "text": "t", "sources": [doc], "actions": []}, {"search_authorized_documents"})
    assert not C.cacheable({"state": "done", "text": "t", "sources": [], "actions": []}, {"search_authorized_documents"})                          # sans source citée
    repo = MemoryRepo()
    ag, user, _ = agent_for(Script("local", [call("get_inventory", {"low_only": True}), text("stock lu"), call("get_inventory", {"low_only": True}), text("stock relu")]), repo)
    ag.gateway = FakeGateway({"/v1/inventory": {"items": [], "total": 0}})
    run(start(repo, (ag, user), "Quel est le stock sous seuil ?"))
    again, _, _ = run(start(repo, (ag, user), "Quel est le stock sous seuil ?"))
    assert again["mode"] != "cached" and len(ag.gateway.calls) == 2                                   # la seconde lecture repasse par l'API


def test_purging_a_user_removes_their_cached_answers():
    cache = C.ResponseCache()
    cache.put("a", {"_owner": "u1"})
    cache.put("b", {"_owner": "u2"})
    assert cache.purge_user("u1") == 1 and cache.get("a") is None and cache.get("b") is not None


# ------------------------------------------------------------------------------------------------------------------------ reprise
def test_an_interrupted_task_is_resumed_under_the_same_id_by_its_owner_only_and_the_write_is_not_doubled():
    repo = MemoryRepo()
    local = Script("local", [call("get_inventory", {"low_only": True}), text("Reprise terminée.")])
    router = SpyRouter(mode="local", azure=None, local=local, retry=0)
    ag = Agent(router=router, registry=REGISTRY, repo=repo, corpus=CORPUS, gateway=FakeGateway({"/v1/inventory": {"items": [], "total": 0}}), settings=Settings())
    runner = TaskRunner(Settings())
    svc = ConversationService(repo, runner, ag)
    owner = Caller("u1", "logistics.demo", frozenset({"logistics"}), "JETON")

    async def go():
        cid = await repo.create_conversation("u1", "t", "staff")
        await repo.add_message(cid, "user", "Quel est le stock sous seuil ?")
        tid = await repo.create_task(cid, "u1", "staff")
        await repo.set_task(tid, state="interrupted", error="service redémarré pendant l'exécution")
        with pytest.raises(NotFound):
            await svc.resume_task(Caller("u2", "x", frozenset({"logistics"}), "J"), tid)             # la tâche d'un autre est introuvable
        out = await svc.resume_task(owner, tid)
        await runner.running[tid]
        with pytest.raises(Conflict):
            await svc.resume_task(owner, tid)                                                         # plus interrompue : pas de seconde reprise
        return tid, out
    tid, out = run(go())
    t = repo.tasks[tid]
    assert out["resumed"] and out["task_id"] == tid and t["state"] == "done" and t["resume_count"] == 1
    assert any(s["type"] == "resume" for s in t["steps"]) and repo.msgs[t["conversation_id"]][-1]["content"] == "Reprise terminée."


# ------------------------------------------------------------------------------------------------------------------------ préférences
def test_explicit_preferences_are_validated_scoped_by_owner_and_audience_and_deletable():
    from pydantic import ValidationError
    from app.schemas.assistant import PreferenceBody
    PreferenceBody(key="report_period", value="7d")
    for bad in ({"key": "report_period", "value": "forever"}, {"key": "color", "value": "x"}, {"key": "language", "value": "fr", "extra": 1}):
        with pytest.raises(ValidationError):
            PreferenceBody(**bad)
    repo = MemoryRepo()

    async def go():
        await repo.set_preference("u1", "staff", "report_period", "30d")
        await repo.set_preference("u1", "customer", "language", "fr")
        assert await repo.get_preferences("u1", "staff") == {"report_period": "30d"}                 # le public « client » du même compte est un autre espace
        assert await repo.get_preferences("u2", "staff") == {}
        assert await repo.delete_preference("u1", "staff", "report_period") == 1
        return await repo.get_preferences("u1", "staff")
    assert run(go()) == {}
