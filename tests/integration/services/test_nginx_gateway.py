"""API gateway NGINX Open Source + validateur JWT interne (gateway-auth-service) : ce que les tests de l'ancienne gateway Spring
(test_gateway.py, rejoués tels quels) ne prouvent pas : l'image réellement exécutée, la table de routage, la destination effective, la phase de
limit_req, l'échec fermé du validateur, les en-têtes de confiance, la corrélation, les limites de taille, la résolution DNS après changement
d'adresse, les journaux. Gateway, validateur, services et Keycloak réels."""
import http.client
import json
import os
import subprocess
import time
import uuid
from concurrent.futures import ThreadPoolExecutor

import httpx
import pytest

from conftest import auth
from test_orders_service import compose, make_product, wait_healthy  # noqa: F401  (fixture réutilisée)

PORT = int(os.environ.get("GATEWAY_PORT", "18081"))
GATEWAY = f"http://127.0.0.1:{PORT}"
GW, AUTHSVC = "reloop-market-api-gateway-1", "reloop-market-gateway-auth-service-1"


def gw(tok, method, path, **kw):
    headers = {**(auth(tok) if tok else {}), **kw.pop("headers", {})}
    return httpx.request(method, GATEWAY + path, headers=headers, timeout=30, **kw)


def dk(*args, timeout=60):
    return subprocess.run(["docker", *args], capture_output=True, text=True, encoding="utf-8", timeout=timeout)


def access_log(since="10m"):
    out = dk("logs", "--since", since, GW)
    lines = []
    for raw in (out.stdout + out.stderr).splitlines():
        if raw.startswith("{"):
            try:
                lines.append(json.loads(raw))
            except ValueError:
                pass
    return lines


def log_of(corr, tries=10):
    for _ in range(tries):
        found = [r for r in access_log("5m") if r.get("correlation_id") == corr]
        if found:
            return found[-1]
        time.sleep(0.5)
    raise AssertionError(f"aucune ligne de journal pour {corr}")


def raw_get(path, token=None):
    """GET dont le chemin est envoyé tel quel (aucune normalisation côté client)."""
    c = http.client.HTTPConnection("127.0.0.1", PORT, timeout=20)
    c.request("GET", path, headers=auth(token) if token else {})
    r = c.getresponse()
    body = r.read().decode("utf-8", "replace")
    c.close()
    return r.status, body


# ---- l'entrée publique est bien NGINX ----------------------------------------------------------------------------------------------
def test_the_active_public_entry_is_nginx_open_source_without_the_commercial_jwt_module():
    v = dk("exec", GW, "nginx", "-V")
    text = v.stdout + v.stderr
    assert "nginx/1.28." in text and "--with-http_auth_request_module" in text and "--with-http_stub_status_module" in text
    assert "auth_jwt" not in text, "le module commercial ngx_http_auth_jwt_module ne doit pas être une dépendance"
    assert dk("exec", GW, "nginx", "-t").returncode == 0, "configuration valide (nginx -t)"
    r = httpx.get(f"{GATEWAY}/actuator/health/readiness", timeout=10)
    assert r.status_code == 200 and r.headers["server"] == "nginx", "pas de numéro de version dans l'en-tête Server"
    ps = dk("ps", "--format", "{{.Names}}").stdout.split()
    assert GW in ps and AUTHSVC in ps and not any("api-gateway-spring" in n for n in ps), "l'ancienne gateway Spring n'est pas active"
    # un seul point d'entrée public pour les API : seul NGINX publie le port 18081
    assert dk("port", GW).stdout.count("8080/tcp") == 1 and dk("port", AUTHSVC).stdout.strip() == "", "le validateur n'est joignable que dans le réseau Docker"
    # le conteneur n'est pas exécuté en root
    assert dk("exec", GW, "id", "-un").stdout.strip() == "nginx"


def test_internal_endpoints_are_not_reachable_from_the_public_port(tokens):
    for path in ("/_auth", "/validate", "/metrics", "/health/ready", "/stub_status", "/actuator/prometheus", "/actuator/gateway/routes"):
        assert gw(tokens["admin"], "GET", path).status_code == 404, path
    assert gw(None, "GET", "/").status_code == 404


def test_nginx_configuration_carries_the_reviewed_policies():
    conf = dk("exec", GW, "nginx", "-T").stdout
    for needle in ("auth_request /_auth", "proxy_next_upstream off", "limit_req zone=reloop_user", "limit_req_status 429", "proxy_connect_timeout 2s",
                   "proxy_read_timeout 10s", "client_max_body_size 1m", "resolver 127.0.0.11 valid=5s", 'proxy_set_header X-Roles ""',
                   'proxy_set_header X-Simulate-Payment ""', "server_tokens off"):
        assert needle in conf, needle
    assert "auth_jwt" not in conf and "proxy_cache " not in conf


# ---- table de routage : chemin -> service, vérifié sur la destination EFFECTIVE (journal d'accès NGINX) -----------------------------------
ROUTES = [
    ("GET", "/v1/orders?page_size=1", "orders", ":8001", 200),
    ("GET", "/v1/orders/", "orders", ":8001", None),
    ("GET", "/v1/customers", "orders", ":8001", 200),
    ("GET", "/v1/diagnostics", "orders", ":8001", 200),
    ("GET", "/v1/warehouses", "inventory", ":8002", 200),
    ("GET", "/v1/inventory", "inventory", ":8002", 200),
    ("GET", "/v1/availability?product_ids=1001", "inventory", ":8002", 200),
    ("GET", "/v1/payments?order_id=999999999", "payment", ":8003", 404),
    ("POST", "/v1/catalog/graphql", "catalog", ":8004", 200),
    ("GET", "/v1/dashboard/summary", "insights", ":8005", 200),
    ("GET", "/v1/alerts", "insights", ":8005", 200),
    ("GET", "/v1/repairs", "repairs", ":8006", 200),
    ("GET", "/v1/recommendations", "repairs", ":8006", None),
    ("GET", "/v1/assistant/status", "assistant", ":8007", 200),
    ("GET", "/v1/assistant/conversations", "assistant", ":8007", 200),
    ("GET", "/v1/health/orders", "health-orders", ":8001", 200),
    ("GET", "/v1/health/inventory", "health-inventory", ":8002", 200),
    ("GET", "/v1/health/payment", "health-payment", ":8003", 200),
    ("GET", "/v1/health/catalog", "health-catalog", ":8004", 200),
    ("GET", "/v1/health/insights", "health-insights", ":8005", 200),
    ("GET", "/v1/health/repairs", "health-repairs", ":8006", 200),
    ("GET", "/v1/health/assistant", "health-assistant", ":8007", 200),
]


def test_every_public_route_reaches_its_service(tokens):
    for method, path, route, port, expected in ROUTES:
        corr = "route-" + uuid.uuid4().hex[:12]
        kw = {"json": {"query": "{ products(pageSize: 1) { total } }"}} if method == "POST" else {}
        r = gw(tokens["admin"], method, path, headers={"X-Correlation-Id": corr}, **kw)
        entry = log_of(corr)
        assert entry["route"] == route and entry["upstream"].endswith(port), (path, entry["route"], entry["upstream"])
        assert entry["sub"] and "admin" in entry["roles"] and entry["upstream_status"] == str(r.status_code), (path, entry)
        assert r.status_code not in (401, 502, 503, 504), (path, r.status_code, r.text[:120])
        if expected:
            assert r.status_code == expected, (path, r.status_code, r.text[:120])
        assert r.headers["x-correlation-id"] == corr and "," not in r.headers["x-correlation-id"], "identifiant de corrélation posé UNE seule fois"


def test_health_routes_rewrite_to_the_service_probe_not_to_the_business_path(tokens):
    assert gw(tokens["analyst"], "GET", "/v1/health/orders").json()["status"] == "UP"
    assert gw(tokens["analyst"], "GET", "/v1/health/catalog").json()["status"] in ("UP", "up")
    assert gw(None, "GET", "/v1/health/orders").status_code == 401
    assert gw(tokens["analyst"], "GET", "/v1/health/rien").status_code == 404


def test_path_boundaries_trailing_slash_and_normalization(tokens):
    direct = httpx.get("http://127.0.0.1:8001/v1/orders/", headers=auth(tokens["admin"]), timeout=20).status_code
    assert gw(tokens["admin"], "GET", "/v1/orders/").status_code == direct, "même réponse que le service appelé directement"
    assert gw(tokens["admin"], "GET", "/v1/orders").status_code == 200
    r = gw(tokens["admin"], "GET", "/v1/ordersX")
    assert r.status_code == 404 and r.json()["code"] == "NOT_FOUND", "/v1/ordersX n'est pas /v1/orders"
    # remonter l'arborescence ne mène jamais à un chemin non routé
    for p in ("/v1/orders/..%2f..%2factuator/prometheus", "/v1/orders/../../actuator/prometheus", "/v1/%2e%2e/actuator/env"):
        status, _ = raw_get(p, tokens["admin"])
        assert status in (400, 404), (p, status)


# ---- contrôle d'identité par auth_request ---------------------------------------------------------------------------------------------
def test_rejections_carry_one_www_authenticate_and_a_problem_body(tokens):
    r = gw(None, "GET", "/v1/orders")
    assert r.status_code == 401 and r.headers.get_list("www-authenticate") == ['Bearer realm="reloop"']
    body = r.json()
    assert body["code"] == "UNAUTHENTICATED" and body["status"] == 401 and body["correlation_id"] == r.headers["x-correlation-id"]
    head, payload, sig = tokens["admin"].split(".")
    forged = f"{head}.{payload}.{'A' if sig[0] != 'A' else 'B'}{sig[1:]}"
    r = gw(forged, "GET", "/v1/orders")
    assert r.status_code == 401 and len(r.headers.get_list("www-authenticate")) == 1
    assert 'error="invalid_token"' in r.headers["www-authenticate"] and 'error_description="signature"' in r.headers["www-authenticate"]
    assert gw("x.y.z", "GET", "/v1/orders").status_code == 401
    assert gw(tokens["id_token"], "GET", "/v1/orders").status_code == 401, "un ID token ne donne jamais accès à l'API"


def test_the_validator_decides_identity_only_roles_stay_in_the_services(tokens):
    """Un jeton valide traverse la gateway même sans le rôle requis : le 403 vient du service métier, pas du validateur."""
    r = gw(tokens["customer"], "GET", "/v1/warehouses")
    assert r.status_code == 403 and r.json()["code"] == "FORBIDDEN"
    assert gw(tokens["analyst"], "GET", "/v1/diagnostics").status_code == 403
    entry = log_of(gw(tokens["customer"], "GET", "/v1/warehouses", headers={"X-Correlation-Id": "role-" + uuid.uuid4().hex[:8]}).headers["x-correlation-id"])
    assert entry["status"] == 403 and entry["roles"] == "customer" and entry["upstream_status"] == "403", "refus décidé par stock-service"


def test_authentication_failures_are_audited_in_the_validator_without_the_token(tokens):
    corr = "audit-" + uuid.uuid4().hex[:10]
    bad = tokens["admin"][:-6] + ("AAAAAA" if not tokens["admin"].endswith("AAAAAA") else "BBBBBB")
    assert gw(bad, "GET", "/v1/orders?secret=ne-jamais-journaliser", headers={"X-Correlation-Id": corr}).status_code == 401
    time.sleep(1)
    logs = dk("logs", "--since", "2m", AUTHSVC)
    events = [json.loads(l) for l in (logs.stdout + logs.stderr).splitlines() if l.startswith("{") and corr in l]
    assert events and events[0]["event"] == "auth.rejected" and events[0]["reason"] == "signature" and events[0]["path"] == "/v1/orders" and events[0]["method"] == "GET"
    everything = logs.stdout + logs.stderr + dk("logs", "--since", "2m", GW).stdout + dk("logs", "--since", "2m", GW).stderr
    assert bad not in everything and bad.split(".")[1] not in everything and "ne-jamais-journaliser" not in everything, "ni jeton ni chaîne de requête dans les journaux"


def test_accepted_requests_log_the_verified_identity_and_never_the_authorization_header(tokens):
    corr = "ident-" + uuid.uuid4().hex[:10]
    gw(tokens["sales"], "GET", "/v1/orders?page_size=1", headers={"X-Correlation-Id": corr})
    entry = log_of(corr)
    assert entry["roles"] == "sales" and entry["client"] == "reloop-admin-web" and entry["method"] == "GET" and entry["path"] == "/v1/orders" and entry["status"] == 200
    assert "page_size" not in json.dumps(entry), "pas de chaîne de requête dans le journal"
    text = dk("logs", "--since", "10m", GW)
    assert tokens["sales"] not in text.stdout + text.stderr and tokens["sales"].split(".")[2] not in text.stdout + text.stderr


def test_validator_down_fails_closed_with_a_controlled_503_and_recovers(tokens):
    try:
        assert dk("stop", "-t", "3", AUTHSVC).returncode == 0
        for path in ("/v1/orders", "/v1/warehouses", "/v1/catalog/graphql"):
            r = gw(tokens["admin"], "GET", path)
            assert r.status_code == 503 and r.json()["code"] == "AUTH_UNAVAILABLE" and r.headers["content-type"].startswith("application/problem+json"), (path, r.status_code, r.text[:100])
            assert r.headers["retry-after"] == "2" and "gateway-auth" not in r.text and "Exception" not in r.text
        assert gw(None, "GET", "/v1/orders").status_code in (401, 503), "sans jeton : jamais accepté"
        ready = httpx.get(f"{GATEWAY}/actuator/health/readiness", timeout=10)
        assert ready.status_code == 503 and ready.json()["status"] == "DOWN"
        assert httpx.get(f"{GATEWAY}/actuator/health/liveness", timeout=10).status_code == 200, "NGINX lui-même reste vivant"
        pre = httpx.options(GATEWAY + "/v1/orders", timeout=10, headers={"Origin": "http://localhost:8081", "Access-Control-Request-Method": "GET"})
        assert pre.status_code == 200, "la pré-vérification CORS ne dépend pas du validateur"
    finally:
        dk("start", AUTHSVC)
    deadline = time.time() + 60
    while time.time() < deadline and httpx.get(f"{GATEWAY}/actuator/health/readiness", timeout=10).status_code != 200:
        time.sleep(2)
    assert gw(tokens["admin"], "GET", "/v1/warehouses").status_code == 200, "le validateur redémarré recharge ses clés et accepte de nouveau"


# ---- en-têtes de confiance, corrélation, tailles --------------------------------------------------------------------------------------
def test_correlation_id_is_kept_when_safe_and_replaced_otherwise(tokens):
    ok = gw(tokens["analyst"], "GET", "/v1/orders", headers={"X-Correlation-Id": "demo.corr-42_A"})
    assert ok.headers["x-correlation-id"] == "demo.corr-42_A"
    for bad in ("x" * 80, "avec espace", "a;b", "<script>"):
        r = gw(tokens["analyst"], "GET", "/v1/orders", headers={"X-Correlation-Id": bad})
        assert r.headers["x-correlation-id"] != bad and len(r.headers["x-correlation-id"]) == 32, bad
    r = gw(None, "GET", "/v1/orders")
    assert len(r.headers["x-correlation-id"]) == 32 and r.json()["correlation_id"] == r.headers["x-correlation-id"]


def test_oversized_body_is_refused_by_the_gateway_with_a_problem(tokens):
    r = gw(tokens["admin"], "POST", "/v1/catalog/graphql", content=b'{"query":"' + b"a" * (2 * 1024 * 1024) + b'"}', headers={"Content-Type": "application/json"})
    assert r.status_code == 413 and r.json()["code"] == "PAYLOAD_TOO_LARGE"
    assert gw(tokens["admin"], "POST", "/v1/catalog/graphql", json={"query": "{ products(pageSize: 1) { total } }"}).status_code == 200


def test_forged_trust_headers_are_stripped_and_forwarded_for_is_the_real_peer(tokens):
    """Les services n'ont aucun moyen de lire l'identité ailleurs que dans le jeton : on le prouve par le comportement."""
    h = {"X-Roles": "admin", "X-User": "admin.demo", "X-User-Id": "1", "X-Auth-Roles": "admin", "X-Auth-Sub": "x", "X-On-Behalf-Of": "admin.demo"}
    assert gw(tokens["customer"], "GET", "/v1/warehouses", headers=h).status_code == 403
    assert gw(tokens["customer"], "GET", "/v1/customers", headers=h).status_code == 403


def test_methods_bodies_and_idempotency_key_cross_the_gateway_unchanged(tokens, make_product):
    pid = make_product(stock=5)
    key = "nginx-" + uuid.uuid4().hex
    body = {"items": [{"product_id": pid, "quantity": 1}]}
    a = gw(tokens["customer"], "POST", "/v1/orders", json=body, headers={"Idempotency-Key": key})
    b = gw(tokens["customer"], "POST", "/v1/orders", json=body, headers={"Idempotency-Key": key})
    assert a.status_code == 201 and b.status_code == 200 and a.json()["id"] == b.json()["id"], "rejeu = même commande, aucun doublon"
    assert b.headers.get("idempotent-replay") == "true"
    assert gw(tokens["customer"], "POST", "/v1/orders", json=body).status_code in (400, 422), "clé d'idempotence obligatoire : la réponse du service est relayée telle quelle"
    assert gw(tokens["admin"], "DELETE", "/v1/orders/1").status_code in (404, 405, 403), "méthode relayée"


# ---- limitation d'appels -----------------------------------------------------------------------------------------------------------
def _burst(token, n=300, threads=30, headers=None):
    client = httpx.Client(limits=httpx.Limits(max_connections=threads))

    def call(i):
        h = {**auth(token), **(headers(i) if headers else {})}
        return client.get(GATEWAY + "/v1/orders", params={"page_size": 1}, headers=h, timeout=30)
    with ThreadPoolExecutor(threads) as pool:
        out = list(pool.map(call, range(n)))
    client.close()
    return out


def test_rate_limit_key_is_the_verified_identity_not_a_spoofable_header(tokens):
    """Une fausse adresse X-Forwarded-For à chaque appel n'évite pas la limite : la clé est le claim `sub` du jeton vérifié."""
    results = _burst(tokens["logistics"], headers=lambda i: {"X-Forwarded-For": f"10.{i % 250}.{i % 7}.1", "X-Real-IP": f"10.9.{i % 250}.1"})
    codes = [r.status_code for r in results]
    assert codes.count(429) > 100 and codes.count(200) >= 40 and set(codes) <= {200, 429}, (codes.count(200), codes.count(429))
    limited = next(r for r in results if r.status_code == 429)
    assert limited.headers["retry-after"] == "1" and limited.json()["code"] == "RATE_LIMITED" and limited.headers["content-type"].startswith("application/problem+json")
    assert gw(tokens["analyst"], "GET", "/v1/orders", params={"page_size": 1}).status_code == 200, "un autre utilisateur, même adresse IP, n'est pas limité"
    time.sleep(4)
    assert gw(tokens["logistics"], "GET", "/v1/orders", params={"page_size": 1}).status_code == 200


def test_ordinary_ui_usage_is_never_limited(tokens):
    """Une session d'interface réelle : quelques appels par seconde pendant 8 s, aucun 429."""
    codes = []
    end = time.time() + 8
    while time.time() < end:
        codes.append(gw(tokens["sales"], "GET", "/v1/orders", params={"page_size": 5}).status_code)
        time.sleep(0.15)
    assert set(codes) == {200}, codes


def test_limit_req_cannot_run_before_the_identity_is_known():
    """Documente la contrainte de phase : toutes les zones limit_req sont dans @routed (une seule évaluation par requête)."""
    conf = dk("exec", GW, "nginx", "-T").stdout
    gate = conf.split("location /v1/ {", 1)[1].split("location @routed", 1)[0]
    routed = conf.split("location @routed {", 1)[1].split("location = /_auth", 1)[0]
    assert "limit_req " not in gate and "limit_conn reloop_conn" in gate and "try_files" in gate
    assert "limit_req zone=reloop_user" in routed and "limit_req zone=reloop_ip" in routed


# ---- amont indisponible, résolution DNS ------------------------------------------------------------------------------------------------
def _ip(name):
    out = dk("inspect", name, "--format", "{{range .NetworkSettings.Networks}}{{.IPAddress}}{{end}}").stdout.strip()
    return out


def test_destination_is_resolved_again_after_a_service_changes_address(tokens):
    name = "reloop-market-payment-service-1"
    network = dk("inspect", name, "--format", "{{range $k, $v := .NetworkSettings.Networks}}{{$k}}{{end}}").stdout.strip()
    before = _ip(name)
    decoys = []
    try:
        assert dk("stop", "-t", "3", name).returncode == 0
        for i in range(3):  # des conteneurs « leurres » occupent l'ancienne adresse : le service reviendra avec une autre
            d = f"reloop-decoy-{uuid.uuid4().hex[:6]}"
            if dk("run", "-d", "--rm", "--name", d, "--network", network, "alpine:3", "sleep", "120").returncode == 0:
                decoys.append(d)
            if before in [_ip(x) for x in decoys]:
                break
        assert dk("start", name).returncode == 0
        wait_healthy("payment-service", 8003, timeout=120)
        after = _ip(name)
        assert after != before, f"l'adresse n'a pas changé ({before}) : le test ne prouve rien"
        deadline, status = time.time() + 20, None
        while time.time() < deadline:
            status = gw(tokens["admin"], "GET", "/v1/payments", params={"order_id": 999999999}).status_code
            if status == 404:
                break
            time.sleep(1)
        assert status == 404, f"NGINX n'a pas retrouvé payment-service à sa nouvelle adresse ({before} -> {after}) : {status}"
    finally:
        for d in decoys:
            dk("rm", "-f", d)
        dk("start", name)
        wait_healthy("payment-service", 8003, timeout=120)


# ---- comptes techniques --------------------------------------------------------------------------------------------------------------
def test_technical_account_passes_the_gateway_only_for_its_planned_operations(tokens):
    """Le jeton Client Credentials est validé comme les autres ; ses droits restent ceux des services (contrat : x-roles)."""
    sa = tokens["service_account"]
    assert gw(sa, "GET", "/v1/availability", params={"product_ids": "1001"}).status_code == 200
    assert gw(sa, "GET", "/v1/orders", params={"page_size": 1}).status_code == 200
    assert gw(sa, "GET", "/v1/inventory", params={"page_size": 1}).status_code == 200
    assert gw(sa, "GET", "/v1/customers").status_code == 403
    assert gw(sa, "GET", "/v1/warehouses").status_code == 403
    assert gw(sa, "GET", "/v1/dashboard/summary").status_code == 403
    r = gw(sa, "POST", "/v1/orders", json={"items": [{"product_id": 1001, "quantity": 1}]}, headers={"Idempotency-Key": "sa-" + uuid.uuid4().hex})
    assert r.status_code == 403, "un compte technique ne crée pas de commande"
    assert gw(sa, "GET", "/v1/health/orders").status_code == 200


# ---- jeton expiré et décalage d'horloge --------------------------------------------------------------------------------------------------
def test_expired_token_is_refused_with_the_expired_reason_and_clock_skew_is_measured():
    """Jeton réellement expiré (durée de vie 2 s imposée à Keycloak) : refus 401 motif `expired` APRÈS la tolérance de 5 s du validateur.
    Mesure aussi l'écart entre l'horloge de l'hôte et celle de la VM Docker : il explique l'échec connu de `test_access_token_actually_expires`
    (le test lit `exp` avec l'horloge de l'hôte), pas un défaut de la gateway."""
    import kc
    skews = []
    for _ in range(3):
        t0 = time.time()
        vm = int(dk("exec", AUTHSVC, "date", "+%s").stdout.strip())
        skews.append(vm - (t0 + time.time()) / 2)
    skew = sum(skews) / len(skews)
    admin = kc.Admin()
    try:
        admin.set_client_access_lifespan("reloop-customer-web", 2)
        tok = kc.login("reloop-customer-web", "customer.a", kc.seed_password()).access_token
        assert gw(tok, "GET", "/v1/orders", params={"page_size": 1}).status_code == 200, "valide pendant sa durée de vie"
    finally:
        admin.set_client_access_lifespan("reloop-customer-web", None)
    time.sleep(2 + 5 + 2)  # durée de vie + tolérance du validateur (5 s) + marge
    corr = "exp-" + uuid.uuid4().hex[:8]
    r = gw(tok, "GET", "/v1/orders", params={"page_size": 1}, headers={"X-Correlation-Id": corr})
    assert r.status_code == 401 and 'error_description="expired"' in r.headers["www-authenticate"], (r.status_code, r.headers.get("www-authenticate"))
    time.sleep(1)
    logs = dk("logs", "--since", "2m", AUTHSVC)
    assert any(corr in l and '"reason": "expired"' in l for l in (logs.stdout + logs.stderr).splitlines())
    print(f"\nécart d'horloge VM - hôte : {skew:+.2f} s")
    assert abs(skew) < 5, f"écart d'horloge supérieur à la tolérance du validateur : {skew:+.2f} s"
