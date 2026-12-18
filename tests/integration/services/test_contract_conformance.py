"""Conformité contrat <-> services EN FONCTIONNEMENT : chaque opération marquée `x-implemented: true` dans l'OpenAPI existe
réellement (ni route absente, ni méthode refusée, ni 500) et applique bien la sécurité déclarée."""
import re
from pathlib import Path

import httpx
import pytest
import yaml

from conftest import auth

SPEC = yaml.safe_load((Path(__file__).resolve().parents[3] / "Backend" / "contracts" / "openapi" / "reloop-api.v1.yaml").read_text(encoding="utf-8"))
OPS = [(p, m, o) for p, v in SPEC["paths"].items() for m, o in v.items() if m in ("get", "post", "put", "delete")]
BASES = {"/v1/auth": 8008, "/v1/availability": 8002, "/v1/customers": 8001, "/v1/orders": 8001, "/v1/offers": 8001, "/v1/carts": 8001, "/v1/catalog": 8004, "/v1/diagnostics": 8001, "/v1/warehouses": 8002, "/v1/inventory": 8002, "/v1/payments": 8003,
         "/v1/dashboard": 8005, "/v1/alerts": 8005, "/v1/alert-incidents": 8005, "/v1/reports/weekly-revenue": 8005, "/v1/reports/monthly-revenue": 8005, "/v1/alert-subscriptions": 8005, "/v1/deliveries": 8001, "/v1/couriers": 8001,  # insights-service : nécessite le profil `data`
         "/v1/repairs": 8006, "/v1/repairers": 8006, "/v1/recommendations": 8006,   # repairs-service (A4 recommandations)
         "/v1/assistant": 8007, "/v1/customer-assistant": 8007}                              # assistant-service (A6 assistant, A9 brouillons) : ajoutés au mapping le 2026-11-13 (ils manquaient depuis leur arrivée dans le contrat)


def base_for(path):
    for prefix, port in BASES.items():
        if path.startswith(prefix):
            return f"http://127.0.0.1:{port}"
    return None


def concrete(path):
    if path == "/v1/availability":
        return path + "?product_ids=1001"
    return re.sub(r"\{[^}]+\}", lambda m: "00000000-0000-0000-0000-000000000000" if "id" in m.group(0) and ("reserv" in path or "payments" in path or "units" in path or "repairs" in path or "repairers" in path or "assistant" in path) else "999999999", path)


IMPLEMENTED = [(p, m, o) for p, m, o in OPS if o.get("x-implemented") is True and not o.get("x-gateway-only") and not o.get("x-public")]  # publiques : test_auth_service.py
NOT_IMPLEMENTED = [(p, m, o) for p, m, o in OPS if o.get("x-implemented") is False]


def test_every_operation_declares_its_implementation_status():
    assert all(o.get("x-implemented") in (True, False) for _, _, o in OPS)
    assert len(IMPLEMENTED) >= 38 and NOT_IMPLEMENTED == []  # tout le contrat est implémenté depuis l'incrément 4 (insights-service)


@pytest.mark.parametrize("path,method,op", IMPLEMENTED, ids=[f"{m.upper()} {p}" for p, m, _ in IMPLEMENTED])
def test_implemented_operation_exists_and_is_secured(tokens, path, method, op):
    base = base_for(path)
    assert base, f"aucun service connu pour {path}"
    url = base + concrete(path)
    anonymous = httpx.request(method.upper(), url, timeout=15)
    assert anonymous.status_code == 401, "sécurité déclarée (securitySchemes) : jeton obligatoire"
    allowed = op["x-roles"]
    denied_role = next((r for r in ("customer", "catalog_manager", "sales", "analyst", "logistics") if r not in allowed), None)
    if denied_role:
        h = {**auth(tokens[denied_role]), "Idempotency-Key": "conformance-key-1"}
        r = httpx.request(method.upper(), url, headers=h, json={} if method != "get" else None, timeout=15)
        assert r.status_code == 403, f"{denied_role} ne figure pas dans x-roles {allowed} : {r.status_code}"
    role = next((r for r in ("admin", "service_account") if r in allowed), allowed[0])   # opérations réservées au client (customer-assistant) : jeton du rôle déclaré
    h = {**auth(tokens[role]), "Idempotency-Key": "conformance-key-2"}
    r = httpx.request(method.upper(), url, headers=h, json={} if method != "get" else None, timeout=15)
    assert r.status_code not in (405, 415, 500, 502, 503), (r.status_code, r.text[:200])
    if r.status_code == 404:
        assert r.json().get("detail") != "ressource introuvable", "route absente du service"


GATEWAY_URL = "http://127.0.0.1:" + __import__("os").environ.get("GATEWAY_PORT", "18081")


@pytest.mark.parametrize("path,method,op", IMPLEMENTED, ids=[f"{m.upper()} {p}" for p, m, _ in IMPLEMENTED])
def test_gateway_exposes_every_implemented_operation_with_identical_answers(tokens, path, method, op):
    """Chaque opération implémentée est routée par la gateway et y reçoit la même réponse (statut) que sur le service direct."""
    role = next((r for r in ("admin", "service_account") if r in op["x-roles"]), op["x-roles"][0])
    h = {**auth(tokens[role]), "Idempotency-Key": "conformance-gw-key"}
    direct = httpx.request(method.upper(), base_for(path) + concrete(path), headers=h, json={} if method != "get" else None, timeout=20)
    via = httpx.request(method.upper(), GATEWAY_URL + concrete(path), headers=h, json={} if method != "get" else None, timeout=20)
    assert via.status_code == direct.status_code, (via.status_code, direct.status_code, via.text[:150])
