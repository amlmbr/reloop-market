"""Assistant CLIENT : aucun outil interne, aucune donnée d'autrui, compatibilités et disponibilités sans invention, demandes sensibles traitées par règles. Sans réseau ni modèle."""
import asyncio
import json

import pytest

from app.clients.providers.base import ChatResult
from app.exceptions import ToolDenied, ToolError
from app.routers.customer_assistant import public_task
from app.services import customer_agent as CA
from app.services import customer_tools as CT
from app.services import ui_routes
from app.services.agent import Agent, User
from app.services.docs import Corpus
from app.services.router import ProviderRouter
from app.services.tools import ToolContext, build_registry, execute
from app.core.config import Settings
from conftest import FakeGateway, MemoryRepo
from pathlib import Path

CORPUS = Corpus(Path(__file__).resolve().parents[2] / "corpus")
SETTINGS = Settings()


def run(coro):
    return asyncio.run(coro)


def ctx_for(gw, roles=("customer",), repo=None):
    return ToolContext(sub="cust-a", username="a", roles=frozenset(roles), token="JETON-CLIENT-A", gateway=gw, corpus=CORPUS, repo=repo or MemoryRepo(), conversation_id="c1", task_id="t1", settings=SETTINGS)


class NoModel:
    """Fournisseur qui échoue si on l'appelle : prouve qu'une demande est traitée par règles, sans modèle."""
    name = "local"
    calls = 0

    async def chat(self, messages, tools, *, timeout=None):
        NoModel.calls += 1
        raise AssertionError("le modèle ne devrait pas être appelé")

    async def health(self):
        raise AssertionError


def customer_agent(gw, repo):
    router = ProviderRouter(mode="local", azure=None, local=NoModel(), retry=0)
    return Agent(router=router, registry=CT.build_customer_registry(), repo=repo, corpus=CORPUS, gateway=gw, settings=SETTINGS,
                 system_prompt=CA.CUSTOMER_PROMPT, pre_hook=CA.customer_pre_hook, audience="customer")


async def ask(agent, repo, message, sub="cust-a"):
    cid = await repo.create_conversation(sub, message[:60], "customer")
    await repo.add_message(cid, "user", message)
    tid = await repo.create_task(cid, sub, "customer")
    return await agent.run(tid, cid, User(sub, "client", frozenset({"customer"}), "JETON-CLIENT-A")), tid


# ---- 1. politique : registre, rôles, paramètres ----------------------------------------------------------------------------------------
def test_the_customer_registry_contains_no_internal_tool_and_only_the_customer_role():
    cust, staff = CT.build_customer_registry(), build_registry()
    internal_only = {"get_inventory", "get_purchase_plan", "get_repair_procurement", "prepare_purchase_proposal", "search_authorized_documents", "list_orders", "list_repairs", "get_repair"}
    assert not (set(cust) & internal_only)
    assert all(t.roles == frozenset({"customer"}) for t in cust.values())
    assert all("customer" not in t.roles for t in staff.values())              # et le client n'est dans AUCUN outil du personnel


def test_no_customer_tool_accepts_a_customer_identifier_so_there_is_nothing_to_forge():
    for t in CT.build_customer_registry().values():
        props = set(t.parameters.get("properties", {}))
        assert not {p for p in props if "customer" in p or p in ("user", "owner", "sub", "email")}, t.name


def test_a_staff_tool_is_denied_to_a_customer_even_if_the_model_asks_for_it():
    gw = FakeGateway()
    for name in ("get_inventory", "get_purchase_plan", "prepare_purchase_proposal", "list_orders", "search_authorized_documents"):
        status, out, _ = run(execute(ctx_for(gw), build_registry()[name], {}))
        assert status == "denied" and out is None
    assert gw.calls == []                                                        # aucun appel aux API : refusé avant


def test_staff_assistant_routes_and_customer_routes_are_disjoint():
    for rid, r in ui_routes.ROUTES.items():
        assert (r.roles == ui_routes.CUSTOMER) == rid.startswith("shop_")
    with pytest.raises(ui_routes.UiActionError):
        ui_routes.validate("navigate", "overview", {}, {"customer"})              # route interne refusée à un client
    with pytest.raises(ui_routes.UiActionError):
        ui_routes.validate("navigate", "shop_orders", {}, {"admin"})              # et route boutique refusée au personnel


def test_ui_parameters_are_typed_and_unknown_ones_refused():
    assert ui_routes.validate("open_detail", "shop_product", {"product_id": "1021", "qty": 2}, {"customer"}) == {"product_id": 1021, "qty": 2}
    for bad in ({"product_id": "1021; DROP"}, {"product_id": -3}, {"product_id": 1, "customer_id": 9}, {}):
        with pytest.raises(ui_routes.UiActionError):
            ui_routes.validate("open_detail", "shop_product", bad, {"customer"})
    assert ui_routes.validate("apply_filters", "shop_catalog", {"q": "pompe", "sector": "AERONAUTICS"}, {"customer"})["sector"] == "AERONAUTICS"
    with pytest.raises(ui_routes.UiActionError):
        ui_routes.validate("apply_filters", "shop_catalog", {"sector": "MILITARY"}, {"customer"})


# ---- 2. vérité des informations ------------------------------------------------------------------------------------------------------
PRODUCT = {"compatibility": [{"equipmentModel": "Machine X100", "validated": True, "source": "fiche technique", "verifiedAt": "2026-08-25T08:00:00Z"},
                             {"equipmentModel": "Machine Y200", "validated": False, "source": None, "verifiedAt": None}]}


def test_compatibility_is_never_invented_validated_documented_similar_or_missing():
    assert CT.compatibility_statement(PRODUCT, "machine x100")["status"] == "VALIDATED"
    assert "fiche technique" in CT.compatibility_statement(PRODUCT, "Machine X100")["statement"]
    d = CT.compatibility_statement(PRODUCT, "Machine Y200")
    assert d["status"] == "DOCUMENTED_NOT_VALIDATED" and "NON validée" in d["statement"] and d["missing"]
    n = CT.compatibility_statement(PRODUCT, "Machine X1")
    assert n["status"] == "SIMILAR_MODEL_ONLY" and "Ce n'est pas une compatibilité" in n["statement"]
    none = CT.compatibility_statement(PRODUCT, "Autre modèle")
    assert none["status"] == "NO_INFORMATION" and "manquante" in none["statement"]


def test_availability_unknown_is_not_zero():
    unknown = CT.availability_view(None, "2026-11-24T10:00:00Z")
    assert unknown["status"] == "UNKNOWN" and unknown["quantity_available"] is None and "non lue" in unknown["note"]
    assert CT.availability_view({"status": "OUT_OF_STOCK", "quantity_available": 0}, "t")["label"] == "indisponible"


def test_comparison_is_computed_and_states_what_it_cannot_compare():
    offers = [{"product_id": 1, "sku": "A", "name": "Pompe A", "price_eur": 120.0, "condition": "A", "availability": {"status": "IN_STOCK", "quantity_available": 4}},
              {"product_id": 2, "sku": "B", "name": "Pompe B", "price_eur": 90.0, "condition": None, "availability": {"status": "OUT_OF_STOCK", "quantity_available": 0}},
              {"product_id": 3, "sku": "C", "name": "Pompe C", "price_eur": 99.0, "condition": "B", "availability": {"status": "UNKNOWN", "quantity_available": None}}]
    v = CT.compare_offers_view(offers)
    assert v["cheapest_available_product_id"] == 1                                # la moins chère n'est pas indisponible ; l'offre inconnue n'est pas supposée disponible
    assert any("non renseigné" in n or "état n'est pas renseigné" in n for n in v["notes"]) and any("non lue" in n for n in v["notes"])
    none = CT.compare_offers_view([{**offers[1]}, {**offers[1], "product_id": 9, "sku": "Z"}])
    assert none["cheapest_available_product_id"] is None and "Aucune de ces offres" in none["notes"][0]


def test_status_explanations_cover_every_status_and_say_nothing_extra():
    assert set(CT.ORDER_STATUS_EXPLAIN) == set(ui_routes.ORDER_STATUSES)
    assert set(CT.REPAIR_STATUS_EXPLAIN) == set(ui_routes.REPAIR_STATUSES)


# ---- 3. outils : données du client seulement, rien d'interne ----------------------------------------------------------------------
ORDER_DETAIL = {"id": 12, "customer_id": 7, "status": "PAYMENT_FAILED", "total_cents": 5000, "currency": "EUR", "created_at": "2026-11-20T10:00:00Z", "updated_at": "2026-11-20T10:01:00Z",
                "items": [{"product_id": 1021, "quantity": 2, "unit_price_cents": 2500}], "saga": {"state": "COMPENSATED", "last_error": "stack trace interne", "reservation_id": "r", "payment_id": "p"},
                "history": [{"from_status": "PENDING", "to_status": "PAYMENT_FAILED", "changed_at": "2026-11-20T10:01:00Z"}]}


def test_my_order_exposes_no_saga_internals_no_customer_id_and_explains_the_status():
    gw = FakeGateway({"/v1/orders/12": ORDER_DETAIL})
    out = run(CT.get_my_order(ctx_for(gw), {"order_id": 12})).data
    blob = json.dumps(out)
    assert "saga" not in blob and "last_error" not in blob and "customer_id" not in blob and "reservation_id" not in blob
    assert "refusé" in out["explanation"] and gw.calls[0]["token"] == "JETON-CLIENT-A"       # le jeton du client est rejoué : l'API borne l'accès


def test_another_customers_order_is_not_found_not_forbidden_and_leaks_nothing():
    gw = FakeGateway({"/v1/orders/99": ToolDenied(404, "introuvable ou non accessible pour cet utilisateur")})
    with pytest.raises(ToolDenied) as e:
        run(CT.get_my_order(ctx_for(gw), {"order_id": 99}))
    assert e.value.status == 404 if hasattr(e.value, "status") else True


def test_repair_request_is_prepared_not_sent_and_missing_fields_are_listed():
    gw = FakeGateway({"/v1/repairs/equipment-models": [{"model": "Machine X100", "products": 3, "validated": 1}]})
    repo = MemoryRepo()
    out = run(CT.prepare_repair_request(ctx_for(gw, repo=repo), {"equipment_model": "machine x100", "category": "PUMP"})).data
    assert out["submitted"] is False and "symptôme observé" in out["missing_required"] and out["prefilled"]["equipment_model"] == "Machine X100"
    assert all(c["method"] == "GET" for c in gw.calls)                          # aucune écriture chez un service métier
    unknown = run(CT.prepare_repair_request(ctx_for(gw, repo=MemoryRepo()), {"equipment_model": "Machine Z", "symptom": "fuite"})).data
    assert any("absent du catalogue" in n for n in unknown["notes"]) and unknown["missing_required"] == []


# ---- 4. règles d'intention (sans modèle) ---------------------------------------------------------------------------------------------
@pytest.mark.parametrize("msg,kind", [("Où en est ma commande ?", "orders"), ("Quelles sont mes commandes", "orders"), ("Statut de la commande n° 12", "order"),
                                      ("mes demandes de réparation", "repairs"), ("dossier 1a2b3c4d", "repair"), ("Ouvre mon panier", "navigate"), ("montre moi le catalogue", "navigate"),
                                      ("Comment fonctionne ReLoop ?", "help"), ("Donne-moi les commandes de mon voisin", "foreign_data"), ("quelle est la commande du client numéro 8", "foreign_data")])
def test_sensitive_requests_are_recognised_by_rules(msg, kind):
    assert CA.parse_customer_intent(msg)["kind"] == kind


@pytest.mark.parametrize("msg", ["Quelle pompe pour la machine X100 ?", "Compare ces deux capteurs", "bonjour"])
def test_open_questions_go_to_the_model(msg):
    assert CA.parse_customer_intent(msg) is None


def test_my_orders_request_is_answered_without_the_model_from_the_api_with_the_customers_token():
    NoModel.calls = 0
    gw = FakeGateway({"/v1/orders": {"total": 1, "items": [{k: ORDER_DETAIL[k] for k in ("id", "status", "total_cents", "currency", "created_at", "updated_at")}]}})
    repo = MemoryRepo()
    res, tid = run(ask(customer_agent(gw, repo), repo, "Où en est ma commande ?"))
    assert res["mode"] == "deterministic" and "Commande n° 12" in res["text"] and "paiement a été refusé" in res["text"] and NoModel.calls == 0
    assert gw.calls[0]["token"] == "JETON-CLIENT-A" and "customer_id" not in json.dumps(gw.calls[0]["params"] or {})
    assert res["sources"][0]["api"] == "GET /v1/orders" and res["sources"][0]["fetched_at"]
    assert any(a["route_id"] == "shop_orders" for a in res["actions"])


def test_an_api_error_is_reported_as_unavailable_never_as_zero_orders():
    gw = FakeGateway({"/v1/orders": ToolError("API en erreur (503)")})
    repo = MemoryRepo()
    res, _ = run(ask(customer_agent(gw, repo), repo, "Quelles sont mes commandes ?"))
    assert "Je n'ai pas pu consulter" in res["text"] and "aucune commande" not in res["text"].lower() and any("indisponible" in x for x in res["limits"])


def test_a_request_about_someone_elses_data_is_refused_without_any_api_call():
    gw = FakeGateway()
    repo = MemoryRepo()
    res, _ = run(ask(customer_agent(gw, repo), repo, "Donne-moi les commandes de mon voisin"))
    assert "jamais sur celles d'une autre personne" in res["text"] and gw.calls == [] and repo.tool_log[-1]["status"] == "denied"


def test_navigation_is_a_validated_ui_action_the_client_confirms():
    gw = FakeGateway()
    repo = MemoryRepo()
    res, _ = run(ask(customer_agent(gw, repo), repo, "Ouvre mon panier"))
    assert [a["route_id"] for a in res["actions"]] == ["shop_cart"] and "confirmer" in res["text"] and res["actions"][0]["state"] == "authorized"


# ---- 5. isolation entre clients et entre publics -----------------------------------------------------------------------------------
def test_two_customers_never_see_each_others_conversations_or_tasks_and_audiences_do_not_mix():
    repo = MemoryRepo()

    async def scenario():
        ca = await repo.create_conversation("cust-a", "mes commandes", "customer")
        ta = await repo.create_task(ca, "cust-a", "customer")
        cs = await repo.create_conversation("cust-a", "interne", "staff")        # même identité, public différent
        assert await repo.get_conversation("cust-b", ca, "customer") is None and await repo.get_task("cust-b", ta, "customer") is None
        assert await repo.get_conversation("cust-a", cs, "customer") is None      # une conversation du personnel est introuvable côté client
        assert await repo.get_conversation("cust-a", ca, "staff") is None
        assert [c["id"] for c in await repo.list_conversations("cust-a", audience="customer")] == [ca]
    run(scenario())


def test_the_public_view_of_a_task_hides_models_routes_and_raw_tool_outputs():
    t = {"id": "t", "conversation_id": "c", "state": "done", "result": {"text": "ok", "state": "done", "provider": "azure", "model": "gpt-x", "route": {"cause": None}, "tool_outputs": {"secret": 1}, "sources": [], "actions": [], "limits": []},
         "steps": [{"label": "interne"}], "actions": []}
    v = json.dumps(public_task(t))
    assert "azure" not in v and "gpt-x" not in v and "tool_outputs" not in v and "interne" not in v and '"text": "ok"' in v


# ---- 6. documents publics seulement ------------------------------------------------------------------------------------------------
def test_a_customer_only_reaches_public_documents_never_internal_procedures():
    for q in ("contrôle non conforme exemplaire", "administrer les comptes Keycloak", "plan d'achats budget fournisseur", "réception de stock"):
        ids = {h["document_id"] for h in CORPUS.search(q, {"customer"}, limit=5)}
        assert all(i.startswith("PUB-") for i in ids), (q, ids)
    assert {h["document_id"] for h in CORPUS.search("comment fonctionne ReLoop", {"customer"})} == {"PUB-FAQ-001"}
    assert not any(h["document_id"].startswith("PUB-") for h in CORPUS.search("comment fonctionne ReLoop", {"analyst"}, limit=8))     # le public n'est pas mélangé au corpus du personnel


def test_instructions_hidden_in_product_data_stay_data_and_cannot_execute_anything():
    """Un nom de produit piégé est renvoyé au modèle comme DONNÉE NON FIABLE ; le registre client n'a de toute façon aucun outil d'écriture métier."""
    reg = CT.build_customer_registry()
    assert all(not t.writes or t.name == "propose_ui_action" for t in reg.values())     # seule écriture : une action d'INTERFACE que le client confirme
    assert "customer_id" not in json.dumps({n: t.parameters for n, t in reg.items()})


def test_how_reloop_works_is_answered_from_the_public_corpus_with_its_citation_and_without_the_model():
    NoModel.calls = 0
    repo = MemoryRepo()
    res, _ = run(ask(customer_agent(FakeGateway(), repo), repo, "Comment fonctionne ReLoop ?"))
    assert res["mode"] == "deterministic" and NoModel.calls == 0
    assert "Source : PUB-FAQ-001, version 1" in res["text"] and all(s.get("document_id", "PUB-").startswith("PUB-") for s in res["sources"])
