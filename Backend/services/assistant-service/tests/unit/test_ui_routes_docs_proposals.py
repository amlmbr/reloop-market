"""Registre d'actions d'interface (validation stricte), recherche documentaire avec droits, brouillons d'achat (empreinte). Fonctions pures, sans réseau."""
import tempfile
from pathlib import Path

import pytest

from app.services import proposals as P
from app.services import ui_routes
from app.services.docs import Corpus

CORPUS = Corpus(Path(__file__).resolve().parents[2] / "corpus")
UUID = "3f2a9c1d-1111-4222-8333-444455556666"
DOC_A = """---
document_id: A
title: T
version: 1
roles: admin
---
## S
procédure secrète alpha
"""


# ---- actions d'interface ------------------------------------------------------------------------------------------------------------
def test_a_known_route_with_typed_params_is_accepted_and_normalized():
    assert ui_routes.validate("apply_filters", "orders_list", {"status": "PAYMENT_FAILED", "period": "today"}, {"analyst"}) == {"status": "PAYMENT_FAILED", "period": "today"}
    assert ui_routes.validate("open_detail", "repair_detail", {"repair_id": UUID.upper()}, {"sales"}) == {"repair_id": UUID}
    assert ui_routes.validate("navigate", "overview", None, {"logistics"}) == {}


@pytest.mark.parametrize("args,code", [
    (("navigate", "admin_secret", {}), "UNKNOWN_ROUTE"),
    (("navigate", "https://evil.example/x", {}), "UNKNOWN_ROUTE"),
    (("execute_js", "overview", {}), "UNKNOWN_ACTION_TYPE"),
    (("open_detail", "orders_list", {}), "TYPE_NOT_ALLOWED_FOR_ROUTE"),
    (("apply_filters", "orders_list", {"status": "DROP TABLE"}), "INVALID_PARAM"),
    (("apply_filters", "orders_list", {"statuts": "PAID"}), "UNKNOWN_PARAM"),
    (("apply_filters", "orders_list", {}), "MISSING_PARAM"),
    (("open_detail", "repair_detail", {}), "MISSING_PARAM"),
    (("open_detail", "repair_detail", {"repair_id": "R-024"}), "INVALID_PARAM"),
    (("prefill_draft", "procurement", {"budget_eur": -5}), "INVALID_PARAM"),
    (("prefill_draft", "procurement", {"budget_eur": True}), "INVALID_PARAM"),
    (("highlight_section", "overview", {"section": "<script>"}), "INVALID_PARAM"),
])
def test_invalid_intents_are_refused_with_a_precise_code(args, code):
    with pytest.raises(ui_routes.UiActionError) as e:
        ui_routes.validate(*args, {"admin"})
    assert e.value.code == code


def test_a_route_outside_the_role_is_forbidden_and_hidden_from_the_catalog():
    with pytest.raises(ui_routes.UiActionError) as e:
        ui_routes.validate("navigate", "observability", {}, {"analyst"})
    assert e.value.code == "ROUTE_FORBIDDEN"
    assert "observability" not in {r["route_id"] for r in ui_routes.public_catalog({"analyst"})}
    assert "observability" in {r["route_id"] for r in ui_routes.public_catalog({"admin"})}


def test_a_customer_role_reaches_no_internal_route_and_staff_reach_no_shop_route():
    cust = {r["route_id"] for r in ui_routes.public_catalog({"customer"})}
    assert cust and all(r.startswith("shop_") for r in cust)                    # un client ne voit QUE des routes de boutique
    for role in ("admin", "sales", "logistics", "analyst", "catalog_manager"):
        assert not any(r["route_id"].startswith("shop_") for r in ui_routes.public_catalog({role}))


def test_the_catalog_never_contains_a_url_or_a_path():
    for r in ui_routes.ROUTES.values():
        assert "/" not in r.route_id and "http" not in r.route_id


# ---- documents et droits ---------------------------------------------------------------------------------------------------------
def test_search_returns_sourced_excerpts_with_document_id_version_and_section():
    hits = CORPUS.search("que faire après un contrôle non conforme", {"logistics"})
    assert hits and hits[0]["document_id"] == "PROC-QC-001" and hits[0]["version"] == 2 and hits[0]["section"] and hits[0]["corpus_version"] == CORPUS.version


def test_rights_apply_before_retrieval_a_forbidden_document_is_never_returned():
    assert any(h["document_id"] == "PROC-ADM-004" for h in CORPUS.search("administration comptes rôles Keycloak", {"admin"}))
    assert all(h["document_id"] != "PROC-ADM-004" for h in CORPUS.search("administration comptes rôles Keycloak", {"analyst", "sales", "logistics"}))


def test_no_match_or_no_role_returns_nothing_instead_of_inventing_a_source():
    assert CORPUS.search("recette de tarte aux pommes", {"admin"}) == []
    assert all(h["document_id"].startswith("PUB-") for h in CORPUS.search("contrôle qualité", {"customer"}))      # un client n'atteint que le corpus PUBLIC
    assert CORPUS.search("contrôle qualité", {"service_account"}) == []                                         # un rôle sans document n'obtient rien
    assert CORPUS.search("", {"admin"}) == []


def test_an_empty_corpus_is_reported_as_unavailable():
    with tempfile.TemporaryDirectory() as d:
        c = Corpus(d)
    assert not c.available and c.version == "vide" and c.search("contrôle", {"admin"}) == []


def test_removing_a_file_revokes_the_document():
    with tempfile.TemporaryDirectory() as d:
        f = Path(d) / "A.md"
        f.write_text(DOC_A, encoding="utf-8")
        assert Corpus(d).search("secrète alpha", {"admin"})
        f.unlink()
        assert Corpus(d).search("secrète alpha", {"admin"}) == []


# ---- brouillons d'achat ---------------------------------------------------------------------------------------------------------------
LINES = [{"product_id": 2, "sku": "B", "quantity": 1, "unit_cost_cents": 5000, "covers": [{"demand_id": "d2"}]},
         {"product_id": 1, "sku": "A", "quantity": 2, "unit_cost_cents": 3000, "covers": [{"demand_id": "d1"}, {"demand_id": "d3"}]}]


def test_content_hash_is_stable_whatever_the_line_order_and_changes_with_any_engaging_field():
    a = P.canonical(20000, LINES)
    b = P.canonical(20000, list(reversed(LINES)))
    assert P.content_hash(a) == P.content_hash(b) and a["total_cents"] == 11000
    assert P.content_hash(P.canonical(20001, LINES)) != P.content_hash(a)                 # montant
    assert P.content_hash(P.canonical(20000, [{**LINES[0], "unit_cost_cents": 5001}, LINES[1]])) != P.content_hash(a)   # prix
    assert P.content_hash(P.canonical(20000, LINES[:1])) != P.content_hash(a)             # lignes


def test_removing_a_line_changes_the_total_and_therefore_the_hash():
    a = P.canonical(20000, LINES)
    r = P.remove_lines(a, {2})
    assert r["total_cents"] == 6000 and P.content_hash(r) != P.content_hash(a) and len(r["lines"]) == 1


def test_only_listed_transitions_exist_and_terminal_states_have_none():
    assert P.can_transition("DRAFT", "PENDING_APPROVAL") and P.can_transition("PENDING_APPROVAL", "APPROVED") and P.can_transition("APPROVED", "EXECUTING")
    assert not P.can_transition("DRAFT", "APPROVED") and not P.can_transition("DRAFT", "COMPLETED") and not P.can_transition("REJECTED", "APPROVED")
    assert all(not P.can_transition(t, s) for t in P.TERMINAL for s in P.STATUSES)


def test_only_admin_approves_and_executes_and_only_creator_roles_prepare():
    assert P.APPROVER_ROLES == {"admin"} and P.EXECUTOR_ROLES == {"admin"} and "analyst" not in P.CREATOR_ROLES and "customer" not in P.CREATOR_ROLES
