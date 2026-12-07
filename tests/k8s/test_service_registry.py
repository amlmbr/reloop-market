"""Kubernetes comme registre de services, sur le cluster réel (`python scripts/k8s.py up`). Tout passe par la passerelle DU CLUSTER
(127.0.0.1:18090) : chaque appel entre services résout donc un nom du registre. Sans cluster, ces tests sont ignorés (et le disent).

    .venv/Scripts/python -m pytest tests/k8s -v
"""
import importlib.util
import json
import subprocess
import sys
import time
import uuid
from pathlib import Path

import httpx
import pytest

ROOT = Path(__file__).resolve().parents[2]
for p in (ROOT / "tests" / "integration" / "auth", ROOT / "Backend" / "database"):
    sys.path.insert(0, str(p))

import kc  # noqa: E402
from run_guard import new_sku  # noqa: E402

_spec = importlib.util.spec_from_file_location("services_conftest", ROOT / "tests" / "integration" / "services" / "conftest.py")
services = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(services)
auth = services.auth

pytestmark = pytest.mark.integration   # écrit dans la pile partagée : verrou d'exécution et purge, comme les autres

GATEWAY = "http://127.0.0.1:18090"
NODE = "reloop-control-plane"


def kubectl(*args: str) -> str:
    r = subprocess.run(["docker", "exec", NODE, "kubectl", "--kubeconfig", "/etc/kubernetes/admin.conf", "-n", "reloop", *args],
                       capture_output=True, text=True, encoding="utf-8", timeout=180)
    assert r.returncode == 0, r.stderr
    return r.stdout


@pytest.fixture(scope="module", autouse=True)
def cluster():
    try:
        httpx.get(f"{GATEWAY}/actuator/health/readiness", timeout=5).raise_for_status()
    except httpx.HTTPError:
        pytest.skip("cluster « reloop » absent : python scripts/k8s.py up")
    services.purge_test_data()
    yield
    services.purge_test_data()


@pytest.fixture(scope="module")
def tokens():
    pw = kc.seed_password()
    out = {name: kc.login(client, user, pw).access_token for name, client, user in (
        ("admin", "reloop-admin-web", "admin.demo"), ("catalog_manager", "reloop-admin-web", "catalog.demo"), ("customer", "reloop-customer-web", "customer.a"))}
    out["service_account"] = kc.service_token()["access_token"]
    return out


def registered(service: str) -> set[str]:
    """Adresses PRÊTES inscrites derrière un nom."""
    slices = json.loads(kubectl("get", "endpointslices", "-l", f"kubernetes.io/service-name={service}", "-o", "json"))
    return {a for s in slices["items"] for e in s.get("endpoints") or [] if e.get("conditions", {}).get("ready", True) for a in e["addresses"]}


def ready_pods(service: str) -> set[str]:
    pods = json.loads(kubectl("get", "pods", "-l", f"app={service}", "-o", "json"))["items"]
    return {p["status"]["podIP"] for p in pods if not p["metadata"].get("deletionTimestamp")
            and any(c["type"] == "Ready" and c["status"] == "True" for c in p["status"].get("conditions", []))}


def gw(token, method, path, **kw):
    headers = {**auth(token), **kw.pop("headers", {})}
    return httpx.request(method, GATEWAY + path, headers=headers, timeout=30, **kw)


def test_each_name_points_to_exactly_its_ready_pods():
    for service, replicas in (("api-gateway", 1), ("gateway-auth-service", 2), ("auth-service", 2), ("catalog-service", 2), ("stock-service", 1),
                              ("orders-service", 1), ("payment-service", 1), ("repairs-service", 1), ("assistant-service", 1)):
        assert registered(service) == ready_pods(service) and len(registered(service)) == replicas, service


def test_every_service_is_reached_by_its_name(tokens):
    for name in ("orders", "inventory", "payment", "catalog", "repairs", "assistant"):
        r = gw(tokens["admin"], "GET", f"/v1/health/{name}")
        assert r.status_code == 200, (name, r.status_code, r.text[:200])


def test_an_order_crosses_four_services_found_through_the_registry(tokens):
    created = gw(tokens["catalog_manager"], "POST", "/v1/catalog/graphql", json={
        "query": "mutation($i: CreateProductInput!){ createProduct(input:$i){ productId } }",
        "variables": {"i": {"sku": new_sku("K"), "name": "Pièce de test Kubernetes", "category": "PUMP", "priceCents": 5000,
                            "attributes": {"voltage": 230, "flow_rate": 150, "pressure": 15, "dimensions": {"length_mm": 100}}, "publish": True}}}).json()
    assert "errors" not in created, created
    pid = created["data"]["createProduct"]["productId"]
    received = gw(tokens["service_account"], "POST", "/v1/inventory", json={"product_id": pid, "warehouse_id": 3, "quantity": 3},
                  headers={"Idempotency-Key": uuid.uuid4().hex})
    assert received.status_code == 201, received.text
    order = gw(tokens["customer"], "POST", "/v1/orders", json={"items": [{"product_id": pid, "quantity": 1}]}, headers={"Idempotency-Key": uuid.uuid4().hex})
    assert order.status_code == 201 and order.json()["status"] == "PAID", order.text     # orders -> catalog, stock, payment
    seen = gw(tokens["customer"], "POST", "/v1/catalog/graphql",
              json={"query": f"{{ product(productId: {pid}) {{ availability {{ quantityAvailable }} }} }}"}).json()           # catalog -> stock (gRPC)
    assert "errors" not in seen and seen["data"]["product"]["availability"]["quantityAvailable"] == 2, seen


def test_a_destroyed_pod_is_replaced_in_the_registry_while_calls_keep_succeeding(tokens):
    before = registered("catalog-service")
    victim = json.loads(kubectl("get", "pods", "-l", "app=catalog-service", "-o", "json"))["items"][0]
    kubectl("delete", "pod", victim["metadata"]["name"], "--wait=false")
    statuses, deadline = [], time.time() + 120
    while time.time() < deadline:
        statuses.append(gw(tokens["admin"], "GET", "/v1/health/catalog").status_code)
        now = registered("catalog-service")
        if len(now) == 2 and victim["status"]["podIP"] not in now:
            break
        time.sleep(0.5)
    after = registered("catalog-service")
    print(f"\nAVANT {sorted(before)}  APRÈS {sorted(after)}  appels pendant le remplacement : {len(statuses)}, codes {sorted(set(statuses))}")
    assert len(after) == 2 and after != before and victim["status"]["podIP"] not in after
    assert statuses and set(statuses) == {200}, statuses


def test_auth_service_is_reachable_by_its_name_and_the_grpc_port_speaks_tls(tokens):
    public = httpx.get(f"{GATEWAY}/v1/auth/config", timeout=30)
    assert public.status_code == 200 and public.json()["code_challenge_method"] == "S256"
    assert gw(tokens["customer"], "GET", "/v1/auth/me").json()["roles"] == ["customer"]
    log = kubectl("logs", "deployment/stock-service", "--tail=2000")
    assert "port 9090 (TLS)" in log and "SANS TLS" not in log


def test_the_catalog_reads_the_stock_over_grpc_tls_inside_the_cluster(tokens):
    query = {"query": "{ products(pageSize: 5) { items { availability { quantityAvailable } } } }"}
    body = gw(tokens["customer"], "POST", "/v1/catalog/graphql", json=query).json()
    assert "errors" not in body, body["errors"][:2]          # sinon STOCK_UNAVAILABLE : certificat refusé ou port injoignable
    assert body["data"]["products"]["items"] and all(i["availability"] is not None for i in body["data"]["products"]["items"])
