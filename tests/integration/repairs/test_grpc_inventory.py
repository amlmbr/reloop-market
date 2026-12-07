"""gRPC stock-service sur les conteneurs RÉELS (vrai Keycloak, vrai PostgreSQL) : droits, arguments, égalité avec le REST,
usage effectif par repairs-service, port non publié.

Le port gRPC n'est joignable que sur le réseau Docker : les appels partent donc d'un petit programme exécuté DANS le conteneur repairs-service
(`docker exec -i`), qui reçoit les jetons sur son entrée standard (jamais en argument de commande)."""
import json
import subprocess
import time
from datetime import datetime

import httpx
import pytest

from conftest import INVENTORY, REPAIRS, auth, certified_unit, create_repair, make_product, new_model, receive_unit

REPAIRS_CONTAINER = "reloop-market-repairs-service-1"
INVENTORY_CONTAINER = "reloop-market-stock-service-1"
UNITS = "BatchListCertifiedUnits"
AVAILABILITY = "BatchGetAvailability"

PROBE = """
import json, sys, grpc
from google.protobuf.json_format import MessageToDict
from inventory.v1 import inventory_pb2 as pb, inventory_pb2_grpc as rpc
tls = grpc.ssl_channel_credentials(open("/certs/ca.crt", "rb").read())
stub = rpc.InventoryAvailabilityStub(grpc.secure_channel("stock-service:9090", tls))
out = []
for call in json.load(sys.stdin):
    request = getattr(pb, call["method"] + "Request")(product_ids=call["ids"])
    metadata = [("authorization", "Bearer " + call["token"])] if call["token"] else []
    try:
        reply = getattr(stub, call["method"])(request, timeout=10, metadata=metadata)
        out.append({"code": "OK", "body": MessageToDict(reply, preserving_proto_field_name=True, always_print_fields_with_no_presence=True)})
    except grpc.RpcError as e:
        out.append({"code": e.code().name})
print(json.dumps(out))
"""


def grpc_calls(*calls: tuple[str, str | None, list[int]]) -> list[dict]:
    payload = json.dumps([{"method": m, "token": t, "ids": ids} for m, t, ids in calls])
    r = subprocess.run(["docker", "exec", "-i", REPAIRS_CONTAINER, "python", "-c", PROBE], input=payload, capture_output=True, text=True, encoding="utf-8", timeout=120)
    assert r.returncode == 0, r.stderr[-2000:]
    return json.loads(r.stdout)


def grpc_count(method: str, status: str) -> float:
    text = httpx.get(f"{INVENTORY}/actuator/prometheus", timeout=30).text
    return sum(float(line.rsplit(" ", 1)[1]) for line in text.splitlines()
               if line.startswith("reloop_grpc_server_requests_seconds_count{") and f'/{method}"' in line and f'status="{status}"' in line)


def test_tokens_roles_and_arguments_are_checked_by_inventory_itself(tokens):
    sa = tokens["service_account"]
    head, payload, signature = sa.split(".")
    forged = f"{head}.{payload}.{signature[::-1]}"
    codes = [r["code"] for r in grpc_calls(
        (UNITS, None, [1]), (UNITS, "pas-un-jeton", [1]), (UNITS, forged, [1]),
        (UNITS, tokens["customer"], [1]), (AVAILABILITY, tokens["customer"], [1]), (UNITS, tokens["sales"], [1]), (AVAILABILITY, tokens["sales"], [1]),
        (UNITS, sa, []), (UNITS, sa, list(range(1, 102))), (UNITS, sa, [0]), (AVAILABILITY, sa, []))]
    # Le client lit la disponibilité (comme GET /v1/availability), jamais les exemplaires.
    assert codes == ["UNAUTHENTICATED"] * 3 + ["PERMISSION_DENIED", "OK", "PERMISSION_DENIED", "OK"] + ["INVALID_ARGUMENT"] * 4


def test_grpc_returns_the_same_stock_as_rest(tokens):
    model = new_model()
    stocked = make_product(tokens, "Pompe gRPC", 4000, [(model, True)])
    empty = make_product(tokens, "Pompe gRPC sans stock", 4000, [(model, True)])
    certified_unit(tokens, stocked, "A")
    certified_unit(tokens, stocked, "B")
    receive_unit(tokens, stocked)  # en attente de contrôle : ne doit apparaître ni en REST ni en gRPC

    units, availability = grpc_calls((UNITS, tokens["service_account"], [empty, stocked]), (AVAILABILITY, tokens["service_account"], [empty, stocked]))

    rest = httpx.get(f"{INVENTORY}/v1/inventory/units", params={"product_id": stocked, "status": "IN_STOCK", "page_size": 100},
                     headers=auth(tokens["service_account"]), timeout=30).json()["items"]
    entries = units["body"]["items"]
    assert [e["product_id"] for e in entries] == [empty, stocked] and entries[0]["units"] == [] and len(rest) == 2
    assert [(u["id"], u["serial_number"], u["grade"], int(u["warehouse_id"])) for u in entries[1]["units"]] == \
           [(u["id"], u["serial_number"], u["grade"], u["warehouse_id"]) for u in rest]
    parse = datetime.fromisoformat
    assert [parse(u["certified_at"]) for u in entries[1]["units"]] == [parse(u["certified_at"]) for u in rest]

    rest_av = httpx.get(f"{INVENTORY}/v1/availability", params={"product_ids": [empty, stocked]}, headers=auth(tokens["service_account"]), timeout=30).json()
    assert [(i["product_id"], int(i["quantity_available"]), i["status"]) for i in availability["body"]["items"]] == \
           [(i["product_id"], i["quantity_available"], i["status"]) for i in rest_av]


def test_a_repair_is_matched_through_grpc(tokens):
    model = new_model()
    pid = make_product(tokens, "Pompe pour dossier gRPC", 4000, [(model, True)])
    best = certified_unit(tokens, pid, "A")
    before = grpc_count(UNITS, "OK")
    r = create_repair(tokens, "customer", model)
    assert r.status_code == 201, r.text
    body = r.json()
    assert body["status"] == "MATCHED" and body["proposals"][0]["unit_serial"] == best["serial_number"], body
    assert grpc_count(UNITS, "OK") >= before + 1


def test_the_grpc_port_is_not_published_on_the_host():
    r = subprocess.run(["docker", "inspect", "-f", "{{json .NetworkSettings.Ports}}", INVENTORY_CONTAINER], capture_output=True, text=True, timeout=60)
    assert r.returncode == 0, r.stderr
    ports = json.loads(r.stdout)
    assert ports.get("8002/tcp") and not ports.get("9090/tcp"), ports


@pytest.fixture(scope="module", autouse=True)
def inventory_is_ready():
    for _ in range(60):
        try:
            if httpx.get(f"{INVENTORY}/actuator/health/readiness", timeout=5).status_code == 200:
                return
        except httpx.HTTPError:
            pass
        time.sleep(2)
    pytest.fail("stock-service n'est pas prêt")


def test_the_first_search_after_a_stock_restart_succeeds(tokens):
    """Après une panne, le canal gRPC de repairs est en échec et attend avant de retenter. La première recherche lancée dès que stock-service
    se dit prêt doit tout de même aboutir (le client attend la reconnexion au lieu d'échouer aussitôt)."""
    model = new_model()
    pid = make_product(tokens, "Pompe pour reprise gRPC", 4000, [(model, True)])
    certified_unit(tokens, pid, "A")
    subprocess.run(["docker", "stop", "-t", "3", INVENTORY_CONTAINER], check=True, capture_output=True, timeout=120)
    try:
        for _ in range(6):   # plusieurs échecs espacés : le délai avant nouvelle tentative du canal atteint son maximum
            assert create_repair(tokens, "customer", model).json()["status"] == "SUBMITTED"
            time.sleep(2)
        rid = create_repair(tokens, "customer", model).json()["id"]
    finally:
        subprocess.run(["docker", "start", INVENTORY_CONTAINER], check=True, capture_output=True, timeout=120)
    for _ in range(200):
        try:
            if httpx.get(f"{INVENTORY}/actuator/health/readiness", timeout=3).status_code == 200:
                break
        except httpx.HTTPError:
            pass
        time.sleep(0.3)
    r = httpx.post(f"{REPAIRS}/v1/repairs/{rid}/match", headers=auth(tokens["customer"]), timeout=60)
    assert r.status_code == 200 and r.json()["status"] == "MATCHED", (r.json().get("status"), r.json().get("match_error"))


TRANSPORT = """
import datetime, grpc
from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
key = ec.generate_private_key(ec.SECP256R1())
name = x509.Name([x509.NameAttribute(x509.NameOID.COMMON_NAME, "autre autorite")])
now = datetime.datetime.now(datetime.timezone.utc)
other = (x509.CertificateBuilder().subject_name(name).issuer_name(name).public_key(key.public_key()).serial_number(1)
         .not_valid_before(now).not_valid_after(now + datetime.timedelta(days=1)).sign(key, hashes.SHA256())).public_bytes(serialization.Encoding.PEM)
def ready(channel):
    try:
        grpc.channel_ready_future(channel).result(timeout=4)
        return True
    except grpc.FutureTimeoutError:
        return False
    finally:
        channel.close()
ours = open("/certs/ca.crt", "rb").read()
print(ready(grpc.secure_channel("stock-service:9090", grpc.ssl_channel_credentials(ours))),
      ready(grpc.insecure_channel("stock-service:9090")),
      ready(grpc.secure_channel("stock-service:9090", grpc.ssl_channel_credentials(other))))
"""


def test_the_grpc_port_speaks_tls_only_and_clients_verify_the_authority():
    r = subprocess.run(["docker", "exec", "-i", REPAIRS_CONTAINER, "python", "-"], input=TRANSPORT, capture_output=True, text=True, timeout=60)
    assert r.returncode == 0, r.stderr[-600:]
    assert r.stdout.split() == ["True", "False", "False"], "TLS accepté ; clair et autorité inconnue refusés"
