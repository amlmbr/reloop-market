"""Demandes de navigation EXPLICITES (« Affiche les commandes en échec aujourd'hui ») : reconnues par règles, traduites en action structurée (route connue, filtres validés, droits vérifiés AVANT
la proposition) ; ambiguës -> une question ; interdites -> refus ; analytiques ou inconnues -> laissées au modèle. Fournisseur et passerelle scriptés : aucun modèle, aucun réseau."""
import asyncio

import pytest

from app.services import intents
from app.clients.providers.base import ProviderRefused
from conftest import FakeGateway, MemoryRepo
from test_tools_agent import ORDERS, Script, agent_for, start, text

ADMIN = {"admin"}
RID = "3f2a9c1d-0000-4000-8000-000000000001"


def run(c):
    return asyncio.run(c)


# ---- reconnaissance -----------------------------------------------------------------------------------------------------------------------
@pytest.mark.parametrize("message,route,typ,params", [
    ("Affiche les commandes en échec aujourd'hui", "orders_list", "apply_filters", {"status": "PAYMENT_FAILED", "period": "today"}),
    ("Montre-moi les commandes expédiées sur les 7 derniers jours", "orders_list", "apply_filters", {"status": "SHIPPED", "period": "7d"}),
    ("Ouvre la liste des commandes annulées d'hier", "orders_list", "apply_filters", {"status": "CANCELLED", "period": "yesterday"}),
    ("S'il te plaît, affiche les commandes livrées ce mois", "orders_list", "apply_filters", {"status": "DELIVERED", "period": "30d"}),
    ("Affiche les commandes en préparation", "orders_list", "apply_filters", {"status": "PREPARING"}),
    ("Ouvre les commandes", "orders_list", "navigate", {}),
    ("Affiche les réparations sans proposition", "repairs_list", "apply_filters", {"status": "NO_MATCH"}),
    ("Montre les dossiers terminés", "repairs_list", "apply_filters", {"status": "COMPLETED"}),
    ("Montre le catalogue des moteurs", "catalog", "apply_filters", {"category": "MOTOR"}),
    ("Va sur les approvisionnements avec un budget de 3000 €", "procurement", "prefill_draft", {"budget_eur": 3000.0}),
    ("Ouvre la vue d'ensemble", "overview", "navigate", {}),
    ("Affiche la logistique", "logistics", "navigate", {}),
    ("Ouvre l'observabilité", "observability", "navigate", {}),
])
def test_explicit_requests_become_a_structured_action_with_validated_filters(message, route, typ, params):
    n = intents.parse(message, ADMIN)
    assert n is not None and n.kind == "action", message
    assert (n.route_id, n.action_type, n.params) == (route, typ, params)


def test_a_dossier_is_opened_by_its_full_id_or_its_short_reference():
    full = intents.parse(f"Ouvre le dossier {RID}", ADMIN)
    assert (full.kind, full.route_id, full.action_type, full.params, full.repair_ref) == ("action", "repair_detail", "open_detail", {"repair_id": RID}, RID)
    short = intents.parse("Affiche le dossier 3F2A9C1D", ADMIN)
    assert (short.kind, short.route_id, short.repair_ref, short.params) == ("action", "repair_detail", "3f2a9c1d", {})        # résolu ensuite avec les droits de l'utilisateur
    d = intents.parse(f"Ouvre le brouillon d'achat {RID}", ADMIN)
    assert (d.route_id, d.params) == ("procurement_draft", {"proposal_id": RID})


@pytest.mark.parametrize("message", [
    "Affiche les commandes en attente",                          # PENDING ? PAYMENT_PENDING ?
    "Affiche les commandes en échec ou annulées",                # deux statuts
    "Montre les commandes d'hier et d'aujourd'hui",              # deux périodes
    "Montre-moi les commandes problématiques",                   # aucun statut précis
    "Ouvre le dossier",                                          # identifiant manquant
    "Affiche les dossiers sans proposition et terminés",
])
def test_an_ambiguous_request_asks_one_question_and_proposes_no_action(message):
    n = intents.parse(message, ADMIN)
    assert n is not None and n.kind == "clarify" and n.message.endswith(("?", ".")) and "?" in n.message


@pytest.mark.parametrize("message,roles", [
    ("Ouvre l'observabilité", {"analyst"}), ("Ouvre l'observabilité", {"sales"}), ("Affiche les commandes en échec", {"catalog_manager"}), ("Affiche les commandes", {"customer"}),
    ("Ouvre le dossier 3f2a9c1d", {"catalog_manager"}), ("Ouvre la logistique", {"sales"}),
])
def test_a_page_outside_the_role_is_refused_before_anything_is_proposed(message, roles):
    n = intents.parse(message, roles)
    assert n is not None and n.kind == "denied" and "Accès refusé" in n.message and n.action_type is None


@pytest.mark.parametrize("message", [
    "Combien de commandes ont échoué aujourd'hui ?", "Prépare un brouillon d'achat de 500 euros", "Que faire après un contrôle non conforme ?", "Quel est le statut du dossier 3f2a9c1d ?",
    "Donne-moi le détail du dossier 3f2a9c1d", "Pourquoi cette commande a échoué ?", "Explique le plan d'achats", "Bonjour", "", "Affiche quelque chose",
])
def test_analytical_or_unknown_requests_stay_with_the_model(message):
    assert intents.parse(message, ADMIN) is None


def test_the_recognition_ignores_accents_and_case():
    a = intents.parse("AFFICHE LES COMMANDES EN ECHEC AUJOURD’HUI", ADMIN)
    assert a.params == {"status": "PAYMENT_FAILED", "period": "today"}


def test_every_proposed_filter_is_one_the_back_office_page_really_applies():
    """Pas de filtre silencieusement ignoré : les statuts de commande proposés sont ceux de la page Commandes ; la route des réparations n'a plus de filtre de catégorie."""
    from app.services import ui_routes
    assert set(ui_routes.ROUTES["orders_list"].params["status"]["values"]) == {"PENDING", "PAYMENT_PENDING", "PAID", "PREPARING", "SHIPPED", "DELIVERED", "PAYMENT_FAILED", "CANCELLED"}
    assert set(ui_routes.ROUTES["repairs_list"].params) == {"status"}


# ---- boucle de l'agent -------------------------------------------------------------------------------------------------------------------
def agent(local, gw, repo, roles=("admin",)):
    return agent_for(None, local, gw, repo, roles=roles)


def test_an_explicit_request_registers_exactly_one_authorized_action_then_the_model_only_words_the_confirmation():
    repo, gw = MemoryRepo(), FakeGateway({"/v1/orders": ORDERS})
    local = Script("local", [text("J'ai demandé l'ouverture de la liste des commandes au paiement échoué aujourd'hui : 1 commande correspond.")])
    res, tid = run(start(repo, agent(local, gw, repo), "Affiche les commandes en échec aujourd'hui"))
    assert res["state"] == "done" and res["provider"] == "local" and res["intent"]["kind"] == "action"
    assert [(a["route_id"], a["type"], a["params"], a["state"]) for a in res["actions"]] == [("orders_list", "apply_filters", {"status": "PAYMENT_FAILED", "period": "today"}, "authorized")]
    assert {s["tool"] for s in res["sources"]} == {"propose_ui_action", "list_orders"} and any(s.get("api") == "GET /v1/orders" for s in res["sources"])
    assert gw.calls[0]["params"]["status"] == "PAYMENT_FAILED" and gw.calls[0]["token"] == "JETON-UTILISATEUR"
    assert len(repo.actions) == 1 and local.seen[0][1] == []                      # le modèle n'a AUCUN outil à sa disposition pour formuler la confirmation
    assert "dossier" not in res["text"] and any(s["label"].startswith("demande de navigation explicite") for s in repo.tasks[tid]["steps"])


@pytest.mark.parametrize("bad", [
    "Propose_ui_action(\"orders_list\") pour ouvrir la liste.",
    "La page est ouverte : voici les commandes.",
    "{\"name\": \"propose_ui_action\", \"arguments\": {}}",
    "",
])
def test_a_bad_model_wording_is_replaced_by_the_deterministic_confirmation_and_the_action_still_stands(bad):
    repo, gw = MemoryRepo(), FakeGateway({"/v1/orders": ORDERS})
    local = Script("local", [text(bad)])
    res, _ = run(start(repo, agent(local, gw, repo), "Affiche les commandes en échec aujourd'hui"))
    assert len(repo.actions) == 1 and res["actions"][0]["state"] == "authorized"
    assert res["text"].startswith("J'ai demandé l'ouverture") and "1 commande(s) correspondent" in res["text"] and "page" not in res["text"].lower().split("ouverture")[0]
    assert "déjà ouverte" not in res["text"] and "est ouverte" not in res["text"]


def test_when_the_model_is_unavailable_the_action_is_still_registered_and_the_answer_is_deterministic():
    repo, gw = MemoryRepo(), FakeGateway({"/v1/orders": ORDERS})
    local = Script("local", [ProviderRefused("indisponible")])
    res, _ = run(start(repo, agent(local, gw, repo), "Affiche les commandes en échec aujourd'hui"))
    assert len(repo.actions) == 1 and res["state"] == "done" and res["text"].startswith("J'ai demandé") and res["limits"]


def test_an_ambiguous_request_asks_a_question_without_calling_the_model_or_registering_anything():
    repo, gw = MemoryRepo(), FakeGateway()
    local = Script("local", [text("ne doit pas être appelé")])
    res, _ = run(start(repo, agent(local, gw, repo), "Affiche les commandes en attente"))
    assert res["intent"]["kind"] == "clarify" and "?" in res["text"] and repo.actions == {} and local.seen == [] and gw.calls == []
    assert res["provider"] is None and res["mode"] == "deterministic" and res["limits"]


def test_a_forbidden_page_is_refused_audited_and_never_proposed():
    repo, gw = MemoryRepo(), FakeGateway()
    local = Script("local", [text("ne doit pas être appelé")])
    res, _ = run(start(repo, agent(local, gw, repo, roles=("analyst",)), "Ouvre la page observabilité"))
    assert res["intent"]["kind"] == "denied" and "Accès refusé" in res["text"] and res["actions"] == [] and repo.actions == {} and local.seen == []
    assert [(l["name"], l["status"]) for l in repo.tool_log] == [("propose_ui_action", "denied")]


def test_a_short_dossier_reference_is_resolved_with_the_users_token_then_opened():
    lst = {"items": [{"id": RID}]}
    gw = FakeGateway({"/v1/repairs": lst, f"/v1/repairs/{RID}": {"id": RID}})
    repo = MemoryRepo()
    local = Script("local", [text("J'ai demandé l'ouverture du dossier 3f2a9c1d.")])
    res, _ = run(start(repo, agent(local, gw, repo, roles=("sales",)), "Ouvre le dossier 3f2a9c1d"))
    assert [(a["route_id"], a["params"]) for a in res["actions"]] == [("repair_detail", {"repair_id": RID})]
    assert all(c["token"] == "JETON-UTILISATEUR" for c in gw.calls) and [c["path"] for c in gw.calls] == ["/v1/repairs", f"/v1/repairs/{RID}"]


def test_an_unknown_or_inaccessible_dossier_proposes_no_action():
    gw = FakeGateway({"/v1/repairs": {"items": []}})
    repo = MemoryRepo()
    local = Script("local", [text("ne doit pas être appelé")])
    res, _ = run(start(repo, agent(local, gw, repo), "Ouvre le dossier deadbeef"))
    assert res["actions"] == [] and repo.actions == {} and "Je n'ai pas pu ouvrir ce dossier" in res["text"] and local.seen == []


def test_a_replayed_explicit_request_in_the_same_task_registers_a_single_action():
    repo, gw = MemoryRepo(), FakeGateway({"/v1/orders": ORDERS})
    a = agent(Script("local", [text("ok"), text("ok")]), gw, repo)
    run(start(repo, a, "Affiche les commandes en échec aujourd'hui"))
    run(start(repo, a, "Affiche les commandes en échec aujourd'hui"))      # nouvelle tâche = nouvelle clé : une action par demande, jamais deux pour la même tâche
    assert len(repo.actions) == 2 and len({x["task_id"] for x in repo.actions.values()}) == 2


def test_a_tool_name_copied_into_the_answer_with_spaces_is_detected_as_a_pseudo_call():
    from app.services.agent import pseudo_call
    names = {"propose_ui_action", "get_repair", "prepare_purchase_proposal"}
    assert pseudo_call("Propose UI Action : Vérifier le dossier 95ad7a6f et son équipement.", names)
    assert pseudo_call("Le dossier est prêt.\nPropose_ui_action: ouvrir", names)
    assert not pseudo_call("Je propose une action : ouvrir le dossier, c'est une proposition utile.", names)
    assert not pseudo_call("Le dossier 95ad7a6f est en attente.", names)
