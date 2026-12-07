"""api-gateway (Spring Cloud Gateway Server WebMVC) : jeton validé à l'entrée, routage, en-têtes d'identité forgés retirés,
limitation d'appels par utilisateur, corrélation, amont indisponible. Gateway et services réels, vrai Keycloak."""
import os
import subprocess
import time
import uuid
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import httpx
import pytest

from conftest import CATALOG, INVENTORY, auth, q
from test_orders_service import make_product, order, get_order, wait_healthy, compose  # noqa: F401  (fixture réutilisée)

GATEWAY = f"http://127.0.0.1:{os.environ.get('GATEWAY_PORT', '18081')}"
ROOT = Path(__file__).resolve().parents[3]


def gw(tok, method, path, **kw):
    headers = {**(auth(tok) if tok else {}), **kw.pop("headers", {})}
    return httpx.request(method, GATEWAY + path, headers=headers, timeout=30, **kw)


def test_gateway_is_ready_and_publishes_no_other_actuator_endpoint():
    assert httpx.get(f"{GATEWAY}/actuator/health/readiness", timeout=10).status_code == 200
    assert httpx.get(f"{GATEWAY}/actuator/env", timeout=10).status_code in (401, 403, 404)
    assert httpx.get(f"{GATEWAY}/actuator/gateway/routes", timeout=10).status_code in (401, 403, 404), "la table de routage n'est pas exposée"


def test_401_for_absent_garbage_tampered_and_id_tokens(tokens):
    paths = ["/v1/orders", "/v1/warehouses", "/v1/payments?order_id=1", "/v1/catalog/graphql"]
    for p in paths:
        assert gw(None, "GET", p).status_code == 401, p
        assert gw("pas-un-jeton", "GET", p).status_code == 401
        assert gw(tokens["id_token"], "GET", p).status_code == 401
    head, body, sig = tokens["admin"].split(".")
    bad = f"{head}.{body}.{'A' if sig[0] != 'A' else 'B'}{sig[1:]}"
    assert gw(bad, "GET", "/v1/orders").status_code == 401
    r = gw(None, "GET", "/v1/orders")
    assert r.headers["content-type"].startswith("application/problem+json") and r.json()["code"] == "UNAUTHENTICATED" and r.json()["correlation_id"]
    assert "é" in r.json()["detail"], "corps encodé en UTF-8"


def test_routing_reaches_each_service_and_matches_direct_answers(tokens):
    assert gw(tokens["logistics"], "GET", "/v1/warehouses").json() == httpx.get(f"{INVENTORY}/v1/warehouses", headers=auth(tokens["logistics"]), timeout=20).json()
    assert gw(tokens["analyst"], "GET", "/v1/orders", params={"page_size": 3}).json()["page_size"] == 3
    assert gw(tokens["analyst"], "GET", "/v1/customers").status_code == 200
    assert gw(tokens["admin"], "GET", "/v1/diagnostics").status_code == 200
    g = gw(tokens["analyst"], "POST", "/v1/catalog/graphql", json={"query": "{ products(pageSize: 1) { total } }"})
    assert g.status_code == 200 and g.json()["data"]["products"]["total"] >= 30
    assert gw(tokens["admin"], "GET", "/v1/payments", params={"order_id": 999999999}).status_code == 404


def test_services_still_enforce_rights_behind_the_gateway(tokens):
    """Défense en profondeur : la gateway authentifie, chaque service autorise."""
    assert gw(tokens["customer"], "GET", "/v1/warehouses").status_code == 403
    assert gw(tokens["customer"], "GET", "/v1/customers").status_code == 403
    assert gw(tokens["analyst"], "GET", "/v1/diagnostics").status_code == 403
    r = gw(tokens["customer"], "POST", "/v1/catalog/graphql", json={"query": 'mutation { archiveProduct(productId: 1001, expectedVersion: 1) { productId } }'})
    assert r.json()["errors"][0]["extensions"]["code"] == "FORBIDDEN"


def test_unrouted_path_is_a_clean_404(tokens):
    r = gw(tokens["admin"], "GET", "/v1/aucune-route/ici")  # (/v1/dashboard/* est routé vers insights-service depuis l'incrément 4)
    assert r.status_code == 404 and r.headers["content-type"].startswith("application/problem+json")
    assert gw(tokens["admin"], "GET", "/n-importe-quoi").status_code in (401, 403, 404)


def test_forged_identity_headers_are_stripped(tokens, make_product):
    # X-Roles / X-User ne donnent aucun droit
    r = gw(tokens["customer"], "POST", "/v1/catalog/graphql", headers={"X-Roles": "admin", "X-User": "admin.demo"},
           json={"query": 'mutation { createProduct(input:{sku:"RL-TST-FORGED1", name:"x", category:PUMP, priceCents:1, attributes:{}}) { productId } }'})
    assert r.json()["errors"][0]["extensions"]["code"] == "FORBIDDEN"
    # X-Simulate-Payment : appliqué en direct (démo), retiré par la gateway
    pid = make_product(stock=4)
    direct = order(tokens["customer"], [(pid, 1)], simulate="decline").json()
    assert direct["status"] == "PAYMENT_FAILED"
    via = gw(tokens["customer"], "POST", "/v1/orders", json={"items": [{"product_id": pid, "quantity": 1}]},
             headers={"Idempotency-Key": "gw-" + uuid.uuid4().hex, "X-Simulate-Payment": "decline"})
    assert via.status_code == 201 and via.json()["status"] == "PAID", "la simulation ne traverse pas la gateway"


def test_order_flow_through_the_gateway_and_customer_isolation(tokens, make_product):
    pid = make_product(stock=5)
    key = "gw-" + uuid.uuid4().hex
    body = {"items": [{"product_id": pid, "quantity": 2}]}
    a = gw(tokens["customer"], "POST", "/v1/orders", json=body, headers={"Idempotency-Key": key})
    b = gw(tokens["customer"], "POST", "/v1/orders", json=body, headers={"Idempotency-Key": key})
    assert a.status_code == 201 and b.status_code == 200 and a.json()["id"] == b.json()["id"] and a.json()["status"] == "PAID"
    assert gw(tokens["customer_b"], "GET", f"/v1/orders/{a.json()['id']}").status_code == 404
    assert gw(tokens["customer"], "GET", f"/v1/orders/{a.json()['id']}").json()["items"][0]["quantity"] == 2


def test_correlation_id_is_echoed(tokens):
    r = gw(tokens["analyst"], "GET", "/v1/orders", headers={"X-Correlation-Id": "gw-corr-123"})
    assert r.headers.get("x-correlation-id", "").split(",")[0].strip() == "gw-corr-123"


def test_rate_limit_is_per_user_and_recovers(tokens):
    # Connexions persistantes : ouvrir 30 connexions neuves simultanées coûte ~3 s sur ce poste (même sans gateway), ce qui masquerait la limite.
    client = httpx.Client(limits=httpx.Limits(max_connections=30))

    def call(_):
        return client.get(GATEWAY + "/v1/orders", params={"page_size": 1}, headers=auth(tokens["sales"]), timeout=30)
    with ThreadPoolExecutor(30) as pool:
        results = list(pool.map(call, range(400)))
    client.close()
    codes = [r.status_code for r in results]
    limited = [r for r in results if r.status_code == 429]
    assert limited and codes.count(200) >= 40 and set(codes) <= {200, 429}, (codes.count(200), codes.count(429))
    r = limited[0]
    assert int(r.headers["retry-after"]) >= 1 and r.json()["code"] == "RATE_LIMITED" and r.headers["content-type"].startswith("application/problem+json")
    assert gw(tokens["analyst"], "GET", "/v1/orders", params={"page_size": 1}).status_code == 200, "un autre utilisateur n'est pas limité"
    time.sleep(4)
    assert gw(tokens["sales"], "GET", "/v1/orders", params={"page_size": 1}).status_code == 200, "le jeton-seau se recharge"


def test_stopped_or_frozen_upstream_gives_a_clean_problem_within_bounded_time(tokens):
    """Service arrêté ou GELÉ (connexion acceptée, aucune réponse) : 502/503/504 au format Problem, jamais une attente illimitée."""
    for action, undo in (("stop", "start"), ("pause", "unpause")):
        changed = False
        try:
            assert compose(action, "payment-service").returncode == 0
            changed = True
            t0 = time.time()
            r = gw(tokens["admin"], "GET", "/v1/payments", params={"order_id": 1})
            assert r.status_code in (502, 503, 504), (action, r.status_code, r.text[:200])
            assert time.time() - t0 < 20, f"{action} : réponse en {time.time() - t0:.1f} s"
            assert r.headers["content-type"].startswith("application/problem+json") and "Exception" not in r.text and "payment-service" not in r.text
            assert gw(tokens["analyst"], "GET", "/v1/orders", params={"page_size": 1}).status_code == 200, "les autres routes restent disponibles"
        finally:
            if changed:
                compose(undo, "payment-service")
                wait_healthy("payment-service", 8003)


# ---- CORS pour les applications web ---------------------------------------------------------------------------------------------
def test_cors_preflight_is_answered_for_declared_web_origins_only():
    pre = lambda origin: httpx.options(GATEWAY + "/v1/orders", timeout=10, headers={
        "Origin": origin, "Access-Control-Request-Method": "POST", "Access-Control-Request-Headers": "authorization,idempotency-key,content-type"})
    ok = pre("http://localhost:8081")
    assert ok.status_code == 200 and ok.headers["access-control-allow-origin"] == "http://localhost:8081", "pré-vérification sans jeton acceptée"
    assert "idempotency-key" in ok.headers["access-control-allow-headers"].lower()
    assert pre("http://localhost:8082").headers["access-control-allow-origin"] == "http://localhost:8082"
    bad = pre("http://evil.example")
    assert "access-control-allow-origin" not in bad.headers and bad.status_code in (403, 401)
    assert ok.headers.get("access-control-allow-credentials") is None, "pas de cookies : jeton Bearer uniquement"


def test_cors_headers_on_real_responses_and_exposed_headers(tokens):
    r = gw(tokens["customer"], "GET", "/v1/orders", headers={"Origin": "http://localhost:8081"})
    assert r.headers["access-control-allow-origin"] == "http://localhost:8081"
    exposed = r.headers.get("access-control-expose-headers", "").lower()
    assert "x-correlation-id" in exposed and "retry-after" in exposed


def test_availability_through_the_gateway_for_a_customer(tokens):
    r = gw(tokens["customer"], "GET", "/v1/availability", params={"product_ids": "1001,1002"})
    assert r.status_code == 200 and len(r.json()) == 2
    assert gw(tokens["customer"], "GET", "/v1/inventory").status_code == 403, "le détail du stock reste interdit aux clients"


# ---- santé des services relayée par la gateway ------------------------------------------------------------------------------------
@pytest.mark.parametrize("service", ["orders", "inventory", "payment", "catalog"])
def test_service_health_through_gateway_requires_a_token_and_reports_status(tokens, service):
    assert gw(None, "GET", f"/v1/health/{service}").status_code == 401
    r = gw(tokens["analyst"], "GET", f"/v1/health/{service}")
    assert r.status_code == 200 and r.json()["status"] in ("UP", "up"), r.text[:100]


def test_service_health_reports_a_stopped_service_as_unavailable(tokens):
    stopped = False
    try:
        assert compose("stop", "payment-service").returncode == 0
        stopped = True
        r = gw(tokens["admin"], "GET", "/v1/health/payment")
        assert r.status_code in (502, 503, 504) and r.headers["content-type"].startswith("application/problem+json")
        assert gw(tokens["admin"], "GET", "/v1/health/orders").status_code == 200, "les autres services restent lisibles"
    finally:
        if stopped:
            compose("start", "payment-service")
            wait_healthy("payment-service", 8003)
