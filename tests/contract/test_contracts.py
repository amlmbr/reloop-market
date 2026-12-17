"""Contrats versionnés : OpenAPI valide, sécurité déclarée sur chaque opération, aucune route ne reçoit de mot de passe."""
import json
from pathlib import Path

import yaml
from openapi_spec_validator import validate

ROOT = Path(__file__).resolve().parents[2]
SPEC = yaml.safe_load((ROOT / "Backend" / "contracts" / "openapi" / "reloop-api.v1.yaml").read_text(encoding="utf-8"))
OPS = [(p, m, o) for p, v in SPEC["paths"].items() for m, o in v.items() if m in ("get", "post", "put", "delete")]


def test_openapi_document_is_valid():
    validate(SPEC)


def test_every_path_is_versioned_and_auth_is_only_a_facade_without_password():
    assert all(p.startswith("/v1/") for p, _, _ in OPS)
    public = {p for p, _, o in OPS if o.get("x-public")}
    # Seules exceptions publiques : la connexion (pas encore de jeton) et la LECTURE d'une photographie de produit par identifiant aléatoire (une balise <img> ne peut pas envoyer
    # de jeton ; les photographies historiques du dépôt sont déjà des fichiers statiques publics ; GET et HEAD seulement, limitée par adresse : ADR-038).
    catalog = {"/v1/catalog/public/products", "/v1/catalog/public/products/{product_id}", "/v1/catalog/public/referentials"}        # catalogue PUBLIÉ sans connexion (ADR-041), lecture seule
    assert public == {f"/v1/auth/{n}" for n in ("config", "authorize", "token", "refresh", "logout")} | {"/v1/catalog/images/{image_id}.jpg"} | catalog, "seules la connexion, les photographies et le catalogue publié sont publics"
    assert all(set(SPEC["paths"][p]) == {"get"} for p in catalog), "le catalogue public ne se lit qu'en GET"
    assert all((o.get("security") == []) == bool(o.get("x-public")) for _, _, o in OPS)
    fields = {f for s in SPEC["components"]["schemas"].values() for f in (s.get("properties") or {})}
    assert not fields & {"password", "client_secret"}, "Keycloak reçoit les mots de passe, jamais nos services"


def test_security_scheme_and_roles_are_declared_everywhere():
    assert SPEC["components"]["securitySchemes"]["oidc"]["type"] == "openIdConnect"
    assert SPEC["security"] == [{"oidc": []}]
    assert [(p, m) for p, m, o in OPS if not o.get("x-roles") and not o.get("x-public")] == []
    assert all(set(o["x-roles"]) <= {"admin", "catalog_manager", "analyst", "logistics", "sales", "customer", "service_account", "courier"} for _, _, o in OPS if not o.get("x-public"))


def test_mutating_money_operations_require_idempotency_key():
    for p, m, o in OPS:
        if (p, m) in {("/v1/orders", "post"), ("/v1/payments", "post"), ("/v1/inventory/reservations", "post")}:
            assert {"$ref": "#/components/parameters/IdempotencyKey"} in o["parameters"], (p, m)


def test_order_input_carries_no_price_or_total():
    props = SPEC["components"]["schemas"]["OrderInput"]["properties"]
    assert "total_cents" not in props and "unit_price_cents" not in props["items"]["items"].get("properties", {})
    assert set(SPEC["components"]["schemas"]["OrderLineInput"]["properties"]) == {"product_id", "quantity"}


def test_event_envelope_schema_is_valid_json_schema():
    import json
    import jsonschema
    jsonschema.Draft202012Validator.check_schema(json.loads((ROOT / "Backend" / "contracts" / "events" / "envelope.v1.json").read_text(encoding="utf-8")))


def test_event_contract_declares_how_personal_data_is_pseudonymised_in_the_lake():
    """Le contrat dit où va `customer_id` dans le lac ; le DDL du pipeline doit le suivre (pas de colonne en clair)."""
    env = json.loads((ROOT / "Backend" / "contracts" / "events" / "envelope.v1.json").read_text(encoding="utf-8"))
    pseudo = env["x-lake"]["pseudonymisation"]
    assert "customer_code" in pseudo["payload.customer_id"] and "RGPD" in pseudo["not_anonymisation"]
    src = (ROOT / "Backend" / "data" / "streaming" / "pipeline.py").read_text(encoding="utf-8")
    assert "customer_code STRING" in src and "customer_id BIGINT" not in src

