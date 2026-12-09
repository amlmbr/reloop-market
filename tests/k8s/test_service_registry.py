"""Kubernetes comme registre de services, sur le cluster réel (`python scripts/k8s.py up`). Tout passe par la passerelle DU CLUSTER
(127.0.0.1:18090) : chaque appel entre services résout donc un nom du registre. Sans cluster, ces tests sont ignorés (et le disent).

    .venv/Scripts/python -m pytest tests/k8s -v
"""
import importlib.util
import json
import subprocess
import sys
import threading
import time
import uuid
from pathlib import Path

import httpx
import pytest

ROOT = Path(__file__).resolve().parents[2]
for p in (ROOT / "tests" / "integration" / "auth", ROOT / "Backend" / "data" / "database"):
    sys.path.insert(0, str(p))

from run_guard import new_sku  # noqa: E402

pytestmark = pytest.mark.integration   # même verrou d'exécution que les autres ; le cluster a ses PROPRES bases, supprimées avec lui

GATEWAY = "http://127.0.0.1:18090"
KEYCLOAK = "http://localhost:18091"
NODE = "reloop-control-plane"

# Le client Keycloak des tests, dans une copie pointée sur le Keycloak DU CLUSTER (celui des autres tests reste celui de Compose).
_spec = importlib.util.spec_from_file_location("kc_cluster", ROOT / "tests" / "integration" / "auth" / "kc.py")
kc = importlib.util.module_from_spec(_spec)
sys.modules["kc_cluster"] = kc
_spec.loader.exec_module(kc)
kc.BASE, kc.ISSUER = KEYCLOAK, f"{KEYCLOAK}/realms/reloop"
kc.OIDC = f"{kc.ISSUER}/protocol/openid-connect"


APPS = ("api-gateway", "gateway-auth-service", "auth-service", "catalog-service", "stock-service", "orders-service", "payment-service",
        "repairs-service", "assistant-service", "insights-service")


def auth(token: str) -> dict:
    return {"Authorization": f"Bearer {token}"}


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


@pytest.fixture(scope="module")
def tokens():
    pw = kc.seed_password()
    out = {name: kc.login(client, user, pw).access_token for name, client, user in (
        ("admin", "reloop-admin-web", "admin.demo"), ("catalog_manager", "reloop-admin-web", "catalog.demo"), ("customer", "reloop-customer-web", "customer.a"),
        ("logistics", "reloop-admin-web", "logistics.demo"))}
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
    for service, replicas in [(name, 2) for name in APPS] + [("postgres", 1), ("mongo", 1), ("keycloak", 1), ("kafka", 1), ("minio", 1)]:
        assert registered(service) == ready_pods(service) and len(registered(service)) == replicas, service


def nodes_of(service: str) -> set[str]:
    pods = json.loads(kubectl("get", "pods", "-l", f"app={service}", "-o", "json"))["items"]
    return {p["spec"]["nodeName"] for p in pods if not p["metadata"].get("deletionTimestamp")}


def test_the_two_copies_of_each_service_run_on_two_different_nodes():
    workers = set(kubectl("get", "nodes", "-l", "!node-role.kubernetes.io/control-plane", "-o", "jsonpath={.items[*].metadata.name}").split())
    assert len(workers) == 2
    for service in APPS:
        assert nodes_of(service) == workers, (service, nodes_of(service))


def test_nothing_in_the_cluster_depends_on_compose():
    """Le nœud n'est relié qu'au réseau de kind : il ne peut pas joindre les conteneurs de Compose, qu'ils tournent ou non."""
    r = subprocess.run(["docker", "inspect", NODE, "--format", "{{json .NetworkSettings.Networks}}"], capture_output=True, text=True, timeout=60)
    assert list(json.loads(r.stdout)) == ["kind"], r.stdout[:200]


def test_every_service_is_reached_by_its_name(tokens):
    for name in ("orders", "inventory", "payment", "catalog", "repairs", "assistant", "insights"):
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


def test_an_event_crosses_the_whole_data_pipeline_inside_the_cluster(tokens):
    """Réception de stock bas -> table outbox -> relais -> Kafka -> Spark -> lac MinIO et schéma analytics -> alerte lue par l'API d'insights."""
    created = gw(tokens["catalog_manager"], "POST", "/v1/catalog/graphql", json={
        "query": "mutation($i: CreateProductInput!){ createProduct(input:$i){ productId } }",
        "variables": {"i": {"sku": new_sku("K"), "name": "Pièce de test pipeline", "category": "PUMP", "priceCents": 5000,
                            "attributes": {"voltage": 230, "flow_rate": 150, "pressure": 15, "dimensions": {"length_mm": 100}}, "publish": True}}}).json()
    pid = created["data"]["createProduct"]["productId"]
    received = gw(tokens["service_account"], "POST", "/v1/inventory", json={"product_id": pid, "warehouse_id": 3, "quantity": 2},
                  headers={"Idempotency-Key": uuid.uuid4().hex})
    assert received.status_code == 201, received.text
    started, deadline, found = time.time(), time.time() + 300, False
    while not found and time.time() < deadline:
        r = gw(tokens["admin"], "GET", "/v1/alerts", params={"type": "LOW_STOCK"})
        assert r.status_code == 200, (r.status_code, r.text[:200])
        found = any(a["id"] == f"LOW_STOCK:{pid}:3" for a in r.json())
        time.sleep(0 if found else 3)
    print(f"\nalerte de stock bas visible après {time.time() - started:.0f} s")
    assert found, "l'alerte n'est jamais arrivée : relais, Kafka ou Spark"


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


def test_auth_service_is_reachable_by_its_name_and_the_grpc_port_requires_mutual_tls(tokens):
    public = httpx.get(f"{GATEWAY}/v1/auth/config", timeout=30)
    assert public.status_code == 200 and public.json()["code_challenge_method"] == "S256"
    assert gw(tokens["customer"], "GET", "/v1/auth/me").json()["roles"] == ["customer"]
    log = kubectl("logs", "deployment/stock-service", "--tail=2000")
    assert "port 9090 (TLS mutuel)" in log and "SANS TLS" not in log


def _availability_is_known(token) -> None:
    query = {"query": "{ products(pageSize: 5) { items { availability { quantityAvailable } } } }"}
    body = gw(token, "POST", "/v1/catalog/graphql", json=query).json()
    assert "errors" not in body, body["errors"][:2]          # sinon STOCK_UNAVAILABLE : certificat refusé ou port injoignable
    assert body["data"]["products"]["items"] and all(i["availability"] is not None for i in body["data"]["products"]["items"])


def test_the_catalog_reads_the_demo_stock_over_grpc_inside_the_cluster(tokens):
    _availability_is_known(tokens["customer"])


def matched_repair(tokens) -> dict:
    """Une demande dont la pièce a un exemplaire certifié : la correspondance exige l'appel gRPC repairs -> stock."""
    model = f"Machine Kubernetes {uuid.uuid4().hex[:8].upper()}"
    product = gw(tokens["catalog_manager"], "POST", "/v1/catalog/graphql", json={
        "query": "mutation($i: CreateProductInput!){ createProduct(input:$i){ productId } }",
        "variables": {"i": {"sku": new_sku("K"), "name": "Pompe de réparation Kubernetes", "category": "PUMP", "priceCents": 4000, "publish": True,
                            "attributes": {"voltage": 230, "flow_rate": 150, "pressure": 15, "dimensions": {"length_mm": 100}},
                            "compatibility": [{"equipmentModel": model, "validated": True, "source": "constructeur"}]}}}).json()
    pid = product["data"]["createProduct"]["productId"]
    unit = gw(tokens["logistics"], "POST", "/v1/inventory/units", json={"product_id": pid, "warehouse_id": 3, "serial_number": f"SN-K8S-{uuid.uuid4().hex[:10].upper()}", "origin": "test"})
    assert unit.status_code == 201, unit.text
    checked = gw(tokens["logistics"], "POST", f"/v1/inventory/units/{unit.json()['id']}/quality-checks", json={"check_type": "FUNCTIONAL", "result": "PASS", "grade": "A"})
    assert checked.status_code == 201, checked.text
    repair = gw(tokens["customer"], "POST", "/v1/repairs", json={"equipment_model": model, "symptom": "Fuite"}, headers={"Idempotency-Key": uuid.uuid4().hex}).json()
    assert repair["status"] == "MATCHED" and not repair["match_error"], repair
    return repair


def test_a_repair_is_matched_with_a_certified_unit_read_over_grpc(tokens):
    """repairs -> stock en gRPC (certificat client), puis réservation de l'exemplaire."""
    repair = matched_repair(tokens)
    accepted = gw(tokens["customer"], "POST", f"/v1/repairs/{repair['id']}/proposals/{repair['proposals'][0]['id']}/accept", headers={"Idempotency-Key": uuid.uuid4().hex})
    assert accepted.status_code == 200 and accepted.json()["status"] == "ACCEPTED", accepted.text


def test_the_forecast_receives_the_stock_movements_as_a_grpc_stream(tokens):
    """repairs -> stock en streaming serveur (TLS mutuel), dans le cluster."""
    r = gw(tokens["admin"], "GET", "/v1/repairs/recommendations/forecast")
    assert r.status_code == 200 and r.json()["categories"], (r.status_code, r.text[:200])


def test_certificates_are_renewed_inside_the_cluster_without_restarting_anything(tokens):
    def served() -> str:
        return kubectl("exec", "deployment/grpc-certs", "-c", "grpc-certs", "--", "openssl", "x509", "-noout", "-serial", "-in", "/server/server.crt")

    restarts = lambda: kubectl("get", "pods", "-o", "jsonpath={.items[*].status.containerStatuses[*].restartCount}")
    before, restarted = served(), restarts()
    kubectl("exec", "deployment/grpc-certs", "-c", "grpc-certs", "--", "env", "RENEW_BEFORE_SECONDS=99999999", "sh", "/scripts/gen-certs.sh")
    assert served() != before
    time.sleep(150)         # le Secret descend dans les Pods au rythme du kubelet, puis le stock relit ses fichiers toutes les 30 s
    for _ in range(4):      # plusieurs appels : les deux Pods du catalogue sont servis
        _availability_is_known(tokens["customer"])
    assert restarts() == restarted


def test_orders_survive_the_replacement_of_the_database_pods(tokens):
    count = lambda: gw(tokens["customer"], "GET", "/v1/orders").json()["total"]
    before = count()
    assert before >= 1
    old = {name: registered(name) for name in ("postgres", "mongo")}
    for name in ("postgres", "mongo"):
        kubectl("delete", "pod", "-l", f"app={name}")
        kubectl("rollout", "status", f"deployment/{name}", "--timeout=240s")
    deadline = time.time() + 180
    while time.time() < deadline:          # les services rouvrent leurs connexions
        r = gw(tokens["customer"], "GET", "/v1/orders")
        if r.status_code == 200 and gw(tokens["admin"], "GET", "/v1/health/catalog").status_code == 200:
            break
        time.sleep(3)
    assert count() == before
    _availability_is_known(tokens["customer"])
    refused = 0
    while True:     # Keycloak garde des connexions mortes après le remplacement : chacune fait refuser UNE connexion, puis tout reprend
        try:
            kc.login("reloop-customer-web", "customer.a", kc.seed_password())
            break
        except (AssertionError, kc.LoginRefused):
            refused += 1
            assert refused <= 5, "Keycloak ne retrouve pas sa base"
            time.sleep(2)
    print(f"connexions Keycloak refusées après le remplacement de PostgreSQL : {refused}")
    assert all(registered(name) != old[name] for name in old)


def test_a_revoked_certificate_is_refused_in_the_cluster_and_its_service_carries_on(tokens):
    """Le certificat révoqué est gardé de côté et rejoué : la liste arrive dans les Pods du stock par le Secret (délai du kubelet)."""
    pod = json.loads(kubectl("get", "pods", "-l", "app=repairs-service", "-o", "json"))["items"][0]["metadata"]["name"]
    kubectl("exec", pod, "--", "sh", "-c", "rm -rf /tmp/avant && mkdir /tmp/avant && cp -L /certs/ca.crt /certs/client.crt /certs/client.key /tmp/avant/")
    probe = ("import sys, grpc\n"
             "from inventory.v1 import inventory_pb2 as pb, inventory_pb2_grpc as rpc\n"
             "read = lambda n: open('/tmp/avant/' + n, 'rb').read()\n"
             "tls = grpc.ssl_channel_credentials(open('/certs/ca.crt','rb').read(), private_key=read('client.key'), certificate_chain=read('client.crt'))\n"
             "stub = rpc.InventoryAvailabilityStub(grpc.secure_channel('stock-service:9090', tls))\n"
             "try:\n"
             "    stub.BatchGetAvailability(pb.BatchGetAvailabilityRequest(product_ids=[1]), timeout=10)\n"
             "    print('OK')\n"
             "except grpc.RpcError as e:\n"
             "    print(e.code().name + ' ' + (e.details() or ''))\n")
    old = lambda: kubectl("exec", pod, "--", "python", "-c", probe).strip()
    assert "révoqué" not in old()
    kubectl("exec", "deployment/grpc-certs", "-c", "grpc-certs", "--", "sh", "/scripts/gen-certs.sh", "revoke", "repairs")
    started, deadline, seen = time.time(), time.time() + 240, ""
    while time.time() < deadline:
        seen = old()
        if "révoqué" in seen:
            break
        time.sleep(5)
    print(f"\nrévocation effective dans le cluster après {time.time() - started:.0f} s : {seen}")
    assert seen.startswith("UNAUTHENTICATED") and "révoqué" in seen
    time.sleep(60)          # le service a reçu son nouveau certificat par le même chemin
    _availability_is_known(tokens["customer"])
    matched_repair(tokens)


def test_the_application_keeps_answering_while_a_worker_node_is_emptied(tokens):
    """Mise en maintenance d'un nœud de travail : ses Pods sont expulsés un par un, l'autre nœud sert pendant ce temps."""
    node = sorted(nodes_of("catalog-service"))[0]
    statuses, trace, stop = [], [], threading.Event()
    began = time.monotonic()

    def probe():
        while not stop.is_set():
            for path in ("/v1/health/catalog", "/v1/health/orders", "/v1/orders"):
                at = time.monotonic()
                try:
                    status = gw(tokens["customer"] if path == "/v1/orders" else tokens["admin"], "GET", path).status_code
                except httpx.HTTPError as e:
                    status = type(e).__name__
                statuses.append((path, status))
                if status != 200 or time.monotonic() - at > 2:
                    trace.append(f"t+{at - began:.1f}s {path} {status} après {time.monotonic() - at:.1f}s")
            time.sleep(0.2)

    watchers = [threading.Thread(target=probe) for _ in range(4)]          # plusieurs clients : l'arrêt d'un Pod dure une fraction de seconde
    for watcher in watchers:
        watcher.start()
    try:
        kubectl("drain", node, "--ignore-daemonsets", "--delete-emptydir-data", "--timeout=300s")
        for service in APPS:
            kubectl("rollout", "status", f"deployment/{service}", "--timeout=300s")
        assert all(node not in nodes_of(service) and len(registered(service)) == 2 for service in APPS)
        _availability_is_known(tokens["customer"])
    finally:
        stop.set()
        for watcher in watchers:
            watcher.join(timeout=60)
        kubectl("uncordon", node)
    failed = [s for s in statuses if s[1] != 200]
    print(f"\nnœud vidé : {node} ; appels pendant l'opération : {len(statuses)}, échecs : {len(failed)} {sorted(set(failed))} ; "
          f"durée {time.monotonic() - began:.0f} s ; lents ou en échec : {trace}")
    assert statuses and len(failed) <= len(statuses) * 0.02, failed
