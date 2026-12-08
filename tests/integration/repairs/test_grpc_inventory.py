"""gRPC stock-service sur les conteneurs RÉELS (vrai Keycloak, vrai PostgreSQL) : droits, arguments, égalité avec le REST,
usage effectif par repairs-service, port non publié.

Le port gRPC n'est joignable que sur le réseau Docker : les appels partent donc d'un petit programme exécuté DANS le conteneur repairs-service
(`docker exec -i`), qui reçoit les jetons sur son entrée standard (jamais en argument de commande)."""
import json
import subprocess
import time
from datetime import datetime
from pathlib import Path

import httpx
import pytest

from conftest import INVENTORY, REPAIRS, auth, certified_unit, create_repair, make_product, new_model, receive_unit

ROOT = Path(__file__).resolve().parents[3]
REPAIRS_CONTAINER = "reloop-market-repairs-service-1"
INVENTORY_CONTAINER = "reloop-market-stock-service-1"
UNITS = "BatchListCertifiedUnits"
AVAILABILITY = "BatchGetAvailability"

PROBE = """
import json, sys, grpc
from google.protobuf.json_format import MessageToDict
from inventory.v1 import inventory_pb2 as pb, inventory_pb2_grpc as rpc
read = lambda name: open("/certs/" + name, "rb").read()
tls = grpc.ssl_channel_credentials(read("ca.crt"), private_key=read("client.key"), certificate_chain=read("client.crt"))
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
now = datetime.datetime.now(datetime.timezone.utc)
def self_signed(common_name):
    key = ec.generate_private_key(ec.SECP256R1())
    name = x509.Name([x509.NameAttribute(x509.NameOID.COMMON_NAME, common_name)])
    cert = (x509.CertificateBuilder().subject_name(name).issuer_name(name).public_key(key.public_key()).serial_number(1)
            .not_valid_before(now).not_valid_after(now + datetime.timedelta(days=1)).sign(key, hashes.SHA256()))
    pem = serialization.Encoding.PEM
    return cert.public_bytes(pem), key.private_bytes(pem, serialization.PrivateFormat.PKCS8, serialization.NoEncryption())
def ready(channel):
    try:
        grpc.channel_ready_future(channel).result(timeout=4)
        return True
    except grpc.FutureTimeoutError:
        return False
    finally:
        channel.close()
def secure(ca, key=None, cert=None):
    return grpc.secure_channel("stock-service:9090", grpc.ssl_channel_credentials(ca, private_key=key, certificate_chain=cert))
read = lambda name: open("/certs/" + name, "rb").read()
ca, key, cert = read("ca.crt"), read("client.key"), read("client.crt")
other_cert, other_key = self_signed("intrus")
print(ready(secure(ca, key, cert)),                       # certificat du service : accepte
      ready(grpc.insecure_channel("stock-service:9090")),  # en clair
      ready(secure(other_cert, key, cert)),                # serveur signe par une autorite inconnue du client
      ready(secure(ca)),                                   # client SANS certificat
      ready(secure(ca, other_key, other_cert)))            # client avec un certificat d'une autre autorite
"""


def probe_transport() -> list[str]:
    r = subprocess.run(["docker", "exec", "-i", REPAIRS_CONTAINER, "python", "-"], input=TRANSPORT, capture_output=True, text=True, timeout=90)
    assert r.returncode == 0, r.stderr[-600:]
    return r.stdout.split()


def test_the_grpc_port_requires_tls_on_both_sides():
    assert probe_transport() == ["True", "False", "False", "False", "False"]


SERIALS = """
import ssl
context = ssl.create_default_context(cafile="/certs/ca.crt")
context.load_cert_chain("/certs/client.crt", "/certs/client.key")
context.set_alpn_protocols(["h2"])
import socket
with socket.create_connection(("stock-service", 9090), timeout=10) as raw, context.wrap_socket(raw, server_hostname="stock-service") as tls:
    server = tls.getpeercert()["serialNumber"]
from cryptography import x509
client = x509.load_pem_x509_certificate(open("/certs/client.crt", "rb").read()).serial_number
print(server, client)
"""


def serials() -> list[str]:
    r = subprocess.run(["docker", "exec", "-i", REPAIRS_CONTAINER, "python", "-"], input=SERIALS, capture_output=True, text=True, timeout=60)
    assert r.returncode == 0, r.stderr[-600:]
    return r.stdout.split()


def test_renewed_certificates_are_used_without_any_restart(tokens):
    """Une passe de renouvellement forcée (« il reste moins que la durée totale ») réémet les certificats : le serveur présente le nouveau,
    le client a le sien, et un dossier est toujours apparié, sans redémarrer aucun conteneur."""
    started = lambda name: subprocess.run(["docker", "inspect", "-f", "{{.State.StartedAt}}", name], capture_output=True, text=True, timeout=60).stdout
    boots = started(REPAIRS_CONTAINER), started(INVENTORY_CONTAINER)
    server_before, client_before = serials()
    renewal = subprocess.run(["docker", "compose", "--profile", "core", "exec", "-T", "-e", "RENEW_BEFORE_SECONDS=99999999", "grpc-certs", "sh", "/gen-certs.sh"],
                             cwd=ROOT, capture_output=True, text=True, timeout=120)
    assert renewal.returncode == 0 and "certificat emis : stock-service" in renewal.stdout, renewal.stdout + renewal.stderr
    for _ in range(30):   # le serveur relit ses fichiers toutes les 30 s
        server_after, client_after = serials()
        if server_after != server_before:
            break
        time.sleep(3)
    assert server_after != server_before and client_after != client_before
    model = new_model()
    certified_unit(tokens, make_product(tokens, "Pompe après renouvellement", 4000, [(model, True)]), "A")
    assert create_repair(tokens, "customer", model).json()["status"] == "MATCHED"
    assert (started(REPAIRS_CONTAINER), started(INVENTORY_CONTAINER)) == boots


CLIENT_RELOAD = """
import datetime, tempfile, time
from concurrent import futures
from pathlib import Path
import grpc
from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from inventory.v1 import inventory_pb2 as pb, inventory_pb2_grpc as rpc
from app.clients.inventory_grpc import InventoryGrpc

class Fake(rpc.InventoryAvailabilityServicer):
    def BatchListCertifiedUnits(self, request, context):
        return pb.BatchListCertifiedUnitsResponse(items=[pb.ProductCertifiedUnits(product_id=i) for i in request.product_ids])

def certificates(folder, tag):
    now, pem = datetime.datetime.now(datetime.timezone.utc), serialization.Encoding.PEM
    name = lambda cn: x509.Name([x509.NameAttribute(x509.NameOID.COMMON_NAME, cn)])
    def issue(cn, issuer=None, issuer_key=None, san=False):
        key = ec.generate_private_key(ec.SECP256R1())
        b = (x509.CertificateBuilder().subject_name(name(cn)).issuer_name(name(issuer or cn)).public_key(key.public_key())
             .serial_number(x509.random_serial_number()).not_valid_before(now - datetime.timedelta(minutes=1))
             .not_valid_after(now + datetime.timedelta(days=1)).add_extension(x509.BasicConstraints(ca=issuer is None, path_length=None), critical=True))
        if san:
            b = b.add_extension(x509.SubjectAlternativeName([x509.DNSName("localhost")]), critical=False)
        return (b.sign(issuer_key or key, hashes.SHA256()).public_bytes(pem),
                key.private_bytes(pem, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()), key)
    ca, _, ca_key = issue("ca-" + tag)
    server, server_key, _ = issue("localhost", "ca-" + tag, ca_key, True)
    client, client_key, _ = issue("repairs-service", "ca-" + tag, ca_key)
    for filename, data in (("ca.crt", ca), ("client.crt", client), ("client.key", client_key)):
        (folder / filename).write_bytes(data)
    return grpc.ssl_server_credentials([(server_key, server)], root_certificates=ca, require_client_auth=True)

def serve(credentials, port=0):
    server = grpc.server(futures.ThreadPoolExecutor(max_workers=2))
    rpc.add_InventoryAvailabilityServicer_to_server(Fake(), server)
    bound = server.add_secure_port("127.0.0.1:%d" % port, credentials)
    server.start()
    return server, bound

with tempfile.TemporaryDirectory() as tmp:
    folder = Path(tmp)
    server, port = serve(certificates(folder, "un"))
    client = InventoryGrpc("localhost:%d" % port, lambda: "jeton", lambda: None, 5.0, *[str(folder / n) for n in ("ca.crt", "client.crt", "client.key")])
    before = client.certified_units([2])
    first = client.channel
    server.stop(None).wait()
    time.sleep(0.05)
    server, _ = serve(certificates(folder, "deux"), port)   # nouvelle autorite des deux cotes : l'ancien canal ne passerait plus
    after = client.certified_units([2])
    print(before == {2: []}, after == {2: []}, client.channel is not first)
    server.stop(None)
"""


def test_the_production_client_rereads_its_renewed_certificates():
    r = subprocess.run(["docker", "exec", "-i", REPAIRS_CONTAINER, "python", "-"], input=CLIENT_RELOAD, capture_output=True, text=True, timeout=90)
    assert r.returncode == 0, r.stderr[-1200:]
    assert r.stdout.split() == ["True", "True", "True"]


STREAM = """
import json, sys, grpc
from datetime import datetime
from inventory.v1 import inventory_pb2 as pb, inventory_pb2_grpc as rpc
read = lambda name: open("/certs/" + name, "rb").read()
tls = grpc.ssl_channel_credentials(read("ca.crt"), private_key=read("client.key"), certificate_chain=read("client.crt"))
stub = rpc.InventoryAvailabilityStub(grpc.secure_channel("stock-service:9090", tls))
out = []
for call in json.load(sys.stdin):
    request = pb.StreamStockMovementsRequest(movement_type=call.get("type", ""))
    if call.get("since"):
        request.since.FromDatetime(datetime.fromisoformat(call["since"]))
    try:
        stream = stub.StreamStockMovements(request, timeout=60, metadata=[("authorization", "Bearer " + call["token"])])
        out.append({"code": "OK", "rows": [[m.id, m.product_id, m.warehouse_id, m.movement_type, m.quantity_delta] for batch in stream for m in batch.items]})
    except grpc.RpcError as e:
        out.append({"code": e.code().name})
print(json.dumps(out))
"""


def streams(*calls: dict) -> list[dict]:
    r = subprocess.run(["docker", "exec", "-i", REPAIRS_CONTAINER, "python", "-c", STREAM], input=json.dumps(calls), capture_output=True, text=True,
                       encoding="utf-8", timeout=180)
    assert r.returncode == 0, r.stderr[-2000:]
    return json.loads(r.stdout)


def rest_movements(token: str) -> list[dict]:
    rows, page = [], 1
    while True:
        body = httpx.get(f"{INVENTORY}/v1/inventory/movements", params={"page": page, "page_size": 100}, headers=auth(token), timeout=30).json()
        rows += body["items"]
        if len(rows) >= body["total"]:
            return rows
        page += 1


def test_the_stream_sends_the_same_journal_as_rest_across_several_chunks(tokens):
    for _ in range(3):  # le journal doit dépasser un paquet du serveur (200) pour que le curseur soit exercé sur la vraie base
        model = new_model()
        certified_unit(tokens, make_product(tokens, "Pompe pour flux gRPC", 4000, [(model, True)]), "A")
    sa = tokens["service_account"]
    rest = rest_movements(sa)
    assert len(rest) > 200, f"journal trop court pour exercer plusieurs paquets : {len(rest)}"
    consumed = [m for m in rest if m["movement_type"] == "CONSUME"]
    since = sorted(m["occurred_at"] for m in consumed)[len(consumed) // 2]

    everything, only_consumed, recent = streams({"token": sa}, {"token": sa, "type": "CONSUME"}, {"token": sa, "type": "CONSUME", "since": since})

    row = lambda m: [m["id"], m["product_id"], m["warehouse_id"], m["movement_type"], m["quantity_delta"]]
    oldest_first = sorted(rest, key=lambda m: (datetime.fromisoformat(m["occurred_at"]), m["id"]))
    assert everything == {"code": "OK", "rows": [row(m) for m in oldest_first]}
    assert only_consumed["rows"] == [row(m) for m in oldest_first if m["movement_type"] == "CONSUME"]
    assert recent["rows"] == [row(m) for m in oldest_first
                              if m["movement_type"] == "CONSUME" and datetime.fromisoformat(m["occurred_at"]) >= datetime.fromisoformat(since)]


def test_the_stream_is_reserved_to_the_same_roles_as_rest(tokens):
    assert [r["code"] for r in streams({"token": tokens["customer"]}, {"token": tokens["sales"]}, {"token": "pas-un-jeton"})] == \
           ["PERMISSION_DENIED", "PERMISSION_DENIED", "UNAUTHENTICATED"]


def test_the_forecast_reads_the_journal_through_the_stream(tokens):
    method = "StreamStockMovements"
    before = grpc_count(method, "OK")
    r = httpx.get(f"{REPAIRS}/v1/repairs/recommendations/forecast", headers=auth(tokens["admin"]), timeout=90)
    assert r.status_code == 200, r.text
    assert grpc_count(method, "OK") >= before + 1
