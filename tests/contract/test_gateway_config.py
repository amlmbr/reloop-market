"""Gateway NGINX : la table de routage couvre CHAQUE chemin du contrat OpenAPI, vers le bon service, et la configuration respecte les règles de
sécurité écrites (pas de module commercial, limit_req seulement après l'identité, pas de reprise des écritures). Lecture des fichiers, sans réseau."""
import re
from datetime import timedelta
from email.utils import parsedate_to_datetime
from pathlib import Path

import pytest
import yaml

pytestmark = pytest.mark.contract

ROOT = Path(__file__).resolve().parents[2]
GATEWAY = ROOT / "Backend" / "gateway"
SPEC = yaml.safe_load((ROOT / "Backend" / "contracts" / "openapi" / "reloop-api.v1.yaml").read_text(encoding="utf-8"))
ROUTES = (GATEWAY / "routes.conf").read_text(encoding="utf-8")
SERVER = (GATEWAY / "templates" / "20-server.conf.template").read_text(encoding="utf-8")


def _map(source: str, variable: str) -> list[tuple[str, str]]:
    body = re.search(r"map \S+ \$" + variable + r" \{(.*?)\n\}", source, re.S).group(1)
    rows = []
    for line in body.splitlines():
        line = line.split("#", 1)[0].strip().rstrip(";")
        if line:
            key, _, value = line.partition(" ")
            rows.append((key, value.strip().strip('"')))
    return rows


def route_of(path: str) -> str:
    """Évalue la table `map $uri $reloop_route` comme NGINX : correspondances exactes d'abord, puis expressions dans l'ordre."""
    rows = _map(ROUTES, "reloop_route")
    for key, value in rows:
        if not key.startswith("~") and key != "default" and key == path:
            return value
    for key, value in rows:
        if key.startswith("~") and re.search(key[1:], path):
            return value
    return "none"


TARGET = dict(_map(ROUTES, "reloop_target"))
PORTS = {"catalog": 8004, "orders": 8001, "inventory": 8002, "payment": 8003, "insights": 8005, "repairs": 8006, "assistant": 8007, "auth": 8008}
EXPECTED = [  # (début du chemin, route) : la table de l'ancienne gateway Spring, reprise ligne à ligne
    ("/v1/auth", "auth"), ("/v1/catalog", "catalog"), ("/v1/orders", "orders"), ("/v1/offers", "orders"), ("/v1/customers", "orders"), ("/v1/deliveries", "orders"), ("/v1/couriers", "orders"), ("/v1/diagnostics", "orders"),
    ("/v1/warehouses", "inventory"), ("/v1/inventory", "inventory"), ("/v1/availability", "inventory"), ("/v1/payments", "payment"),
    ("/v1/dashboard", "insights"), ("/v1/alerts", "insights"), ("/v1/alert-incidents", "insights"), ("/v1/reports/weekly-revenue", "insights"), ("/v1/alert-subscriptions", "insights"), ("/v1/repairs", "repairs"), ("/v1/recommendations", "repairs"), ("/v1/assistant", "assistant"), ("/v1/customer-assistant", "assistant"),
]


def test_every_openapi_path_is_routed_to_the_expected_service():
    paths = [re.sub(r"\{[^}]+\}", "1", p) for p in SPEC["paths"]]
    unrouted = [p for p in paths if route_of(p) == "none" and not p.startswith("/v1/health/")]
    assert unrouted == [], f"chemins du contrat sans route NGINX : {unrouted}"
    for p in paths:
        if p.startswith("/v1/health/"):
            continue
        want = next(r for prefix, r in EXPECTED if p == prefix or p.startswith(prefix + "/"))
        assert route_of(p) == want, (p, route_of(p), want)


@pytest.mark.parametrize("service", sorted(PORTS))
def test_each_route_targets_the_service_dns_name_and_port_of_compose(service):
    host = "stock" if service == "inventory" else service      # le domaine /v1/inventory est servi par stock-service
    assert TARGET[service] == f"{host}-service:{PORTS[service]}"


def test_prefix_boundaries_follow_the_spring_semantics():
    assert route_of("/v1/orders") == "orders" and route_of("/v1/orders/12") == "orders" and route_of("/v1/orders/") == "orders"
    assert route_of("/v1/ordersX") == "none" and route_of("/v1/orders-evil") == "none"
    assert route_of("/v1/repairs") == "repairs" and route_of("/v1/repairs/3/match") == "repairs" and route_of("/v1/repairsX") == "none"
    assert route_of("/v1/diagnostics") == "orders" and route_of("/v1/diagnostics/x") == "none"
    assert route_of("/actuator/prometheus") == "none" and route_of("/v1/health/rien") == "none"


def test_health_routes_rewrite_each_service_to_its_own_readiness_probe():
    rewrite = dict(_map(ROUTES, "reloop_rewrite"))
    for svc in ("orders", "inventory", "payment"):
        assert rewrite[f"health-{svc}"] == "/actuator/health/readiness"
    for svc in ("catalog", "insights", "repairs", "assistant", "auth"):
        assert rewrite[f"health-{svc}"] == "/health/ready"


def test_security_rules_of_the_configuration():
    every = "\n".join(p.read_text(encoding="utf-8") for p in GATEWAY.rglob("*") if p.is_file() and p.suffix in ("", ".conf", ".template", ".sh", ".inc") and p.name != "README.md")
    assert not re.search(r"^\s*auth_jwt", every, re.M), "ngx_http_auth_jwt_module est commercial : le jeton est validé par auth_request"
    assert "auth_request /_auth;" in every and "internal;" in SERVER
    # limit_req ne s'exécute qu'une fois par requête : jamais dans la location qui porte auth_request
    gate = SERVER.split("location /v1/ {", 1)[1].split("location @routed", 1)[0]
    routed = SERVER.split("location @routed {", 1)[1].split("location = /_auth", 1)[0]
    assert "limit_req " not in gate and "limit_req zone=reloop_user" in routed
    proxy = (GATEWAY / "templates" / "proxy.inc.template").read_text(encoding="utf-8")
    assert "proxy_next_upstream off;" in proxy, "aucune reprise automatique d'une écriture"
    for header in ("X-User", "X-Roles", "X-User-Id", "X-On-Behalf-Of", "X-Simulate", "X-Simulate-Payment"):
        assert f'proxy_set_header {header} "";' in proxy, f"{header} doit être retiré (ancien HeaderSanitizerFilter)"
    assert re.search(r"limit_req_zone \$auth_sub", (GATEWAY / "templates" / "10-http.conf.template").read_text(encoding="utf-8"))
    assert "$http_x_forwarded_for" not in every, "aucune clé de limitation ni décision issue d'un en-tête librement modifiable"


def test_the_paths_open_without_a_token_are_exactly_the_public_ones_of_the_contract():
    pattern = re.search(r"location ~ (\^/v1/auth/\S+) \{", SERVER).group(1)
    assert {p for p, v in SPEC["paths"].items() if re.search(pattern, p)} == {p for p, v in SPEC["paths"].items() for o in v.values() if isinstance(o, dict) and o.get("x-public")}
    block = SERVER.split(f"location ~ {pattern} {{", 1)[1].split("location /v1/ {", 1)[0]
    assert "limit_req zone=reloop_login" in block


def test_a_deprecated_route_is_cut_exactly_at_its_sunset_date():
    text = (GATEWAY / "deprecations.conf").read_text(encoding="utf-8")
    sunsets = re.findall(r'^\s+~\^(/v1/\S+?)\(\\\?\|\$\)\s+"(\w{3}, [^"]+ GMT)";', text, re.M)
    retired = re.findall(r'^\s+"~(\^[^"]+)"\s+"1";', text, re.M)
    assert len(sunsets) == len(retired) == 1, "chaque route avec un Sunset a sa règle d'arrêt"
    path, sunset = sunsets[0]
    day = parsedate_to_datetime(sunset)
    rule = re.compile(retired[0])
    stamp = lambda moment: f"{moment.strftime('%Y-%m-%dT%H:%M:%S')}+00:00 {path}"
    assert not rule.search(stamp(day - timedelta(seconds=1))) and not rule.search(stamp(day - timedelta(days=400)))
    assert all(rule.search(stamp(day + timedelta(days=d))) for d in (0, 1, 24, 200, 500, 4000))
    assert "if ($reloop_retired) { return 410; }" in SERVER


def test_runtime_image_is_pinned_and_runs_unprivileged():
    dockerfile = (GATEWAY / "Dockerfile").read_text(encoding="utf-8")
    assert re.search(r"^FROM nginx:1\.28\.\d+-alpine-otel$", dockerfile, re.M), "version de NGINX explicite (jamais latest)"
    assert re.search(r"^USER nginx$", dockerfile, re.M)
