"""Révocation d'un certificat client et rotation de l'autorité du gRPC interne, sur les conteneurs réels et sans redémarrer aucun service.

Les sondes s'exécutent DANS repairs-service (le port gRPC n'est pas publié) avec une copie des certificats faite avant l'opération."""
import json
import subprocess
import time
from pathlib import Path

from conftest import certified_unit, create_repair, make_product, new_model

ROOT = Path(__file__).resolve().parents[3]
REPAIRS_CONTAINER = "reloop-market-repairs-service-1"
STOCK_CONTAINER = "reloop-market-stock-service-1"

# Une ligne lue sur l'entrée standard = un appel ; le canal reste le MÊME d'un appel à l'autre.
CALLER = """
import sys, grpc
from inventory.v1 import inventory_pb2 as pb, inventory_pb2_grpc as rpc
folder, token = sys.argv[1], sys.stdin.readline().strip()
read = lambda name: open(folder + "/" + name, "rb").read()
tls = grpc.ssl_channel_credentials(read("ca.crt"), private_key=read("client.key"), certificate_chain=read("client.crt"))
stub = rpc.InventoryAvailabilityStub(grpc.secure_channel("stock-service:9090", tls))
for _ in sys.stdin:
    try:
        stub.BatchGetAvailability(pb.BatchGetAvailabilityRequest(product_ids=[1]), timeout=10, metadata=[("authorization", "Bearer " + token)])
        print("OK|", flush=True)
    except grpc.RpcError as e:
        print(e.code().name + "|" + (e.details() or "").replace("\\n", " "), flush=True)
"""


class Caller:
    def __init__(self, folder: str, token: str):
        self.process = subprocess.Popen(["docker", "exec", "-i", REPAIRS_CONTAINER, "python", "-c", CALLER, folder], stdin=subprocess.PIPE,
                                        stdout=subprocess.PIPE, text=True, encoding="utf-8")
        self._send(token)

    def _send(self, line: str) -> None:
        self.process.stdin.write(line + "\n")
        self.process.stdin.flush()

    def call(self) -> tuple[str, str]:
        self._send("appel")
        code, _, detail = self.process.stdout.readline().strip().partition("|")
        return code, detail

    def close(self) -> None:
        self.process.stdin.close()
        self.process.wait(timeout=30)


def copy_certificates(folder: str) -> None:
    subprocess.run(["docker", "exec", REPAIRS_CONTAINER, "sh", "-c", f"rm -rf {folder} && cp -rL /certs {folder}"], check=True, capture_output=True, timeout=60)


def certificates(*args: str, **environment: str) -> str:
    env = [x for key, value in environment.items() for x in ("-e", f"{key}={value}")]
    r = subprocess.run(["docker", "compose", "--profile", "core", "exec", "-T", *env, "grpc-certs", "sh", "/gen-certs.sh", *args],
                       cwd=ROOT, capture_output=True, text=True, timeout=120)
    assert r.returncode == 0, r.stdout + r.stderr
    return r.stdout


def started() -> str:
    return subprocess.run(["docker", "inspect", "-f", "{{.State.StartedAt}}", REPAIRS_CONTAINER, STOCK_CONTAINER], capture_output=True, text=True, timeout=60).stdout


def a_repair_is_still_matched(tokens) -> None:
    """Parcours réel repairs -> stock en gRPC avec les certificats en cours."""
    model = new_model()
    certified_unit(tokens, make_product(tokens, "Pompe certificats", 4000, [(model, True)]), "A")
    created = create_repair(tokens, "customer", model).json()
    assert created["status"] == "MATCHED" and not created["match_error"], created


def test_a_revoked_client_certificate_is_refused_even_on_an_open_connection(tokens):
    boots = started()
    copy_certificates("/tmp/avant-revocation")
    open_connection = Caller("/tmp/avant-revocation", tokens["service_account"])
    try:
        assert open_connection.call()[0] == "OK"
        assert "certificat revoque : /repairs" in certificates("revoke", "repairs")
        time.sleep(1)
        assert open_connection.call() == ("UNAUTHENTICATED", "certificat client révoqué")
    finally:
        open_connection.close()
    for folder, expected in (("/tmp/avant-revocation", "UNAUTHENTICATED"), ("/certs", "OK")):
        fresh = Caller(folder, tokens["service_account"])
        try:
            assert fresh.call()[0] == expected, folder
        finally:
            fresh.close()
    a_repair_is_still_matched(tokens)          # le service a repris son nouveau certificat tout seul
    assert started() == boots


def test_the_authority_is_replaced_without_interruption_then_the_old_one_is_refused(tokens):
    boots = started()
    copy_certificates("/tmp/ancienne-autorite")
    before = authority_fingerprint()
    certificates("rotate-ca")                           # 1. nouvelle autorité, acceptée à côté de l'ancienne
    assert authority_fingerprint() != before
    time.sleep(35)                                      # le serveur relit sa liste de confiance toutes les 30 s
    a_repair_is_still_matched(tokens)
    assert "certificat emis : stock-service" in certificates()      # 2. certificats réémis par la nouvelle autorité
    time.sleep(35)
    a_repair_is_still_matched(tokens)
    assert "ancienne autorite retiree" in certificates(PREVIOUS_GRACE_SECONDS="0")      # 3. l'ancienne n'est plus acceptée
    time.sleep(35)
    a_repair_is_still_matched(tokens)
    old = Caller("/tmp/ancienne-autorite", tokens["service_account"])
    try:
        assert old.call()[0] in ("UNAVAILABLE", "UNAUTHENTICATED")
    finally:
        old.close()
    assert started() == boots


def authority_fingerprint() -> str:
    r = subprocess.run(["docker", "compose", "--profile", "core", "exec", "-T", "grpc-certs", "openssl", "x509", "-noout", "-fingerprint", "-sha256",
                        "-in", "/authority/ca.crt"], cwd=ROOT, capture_output=True, text=True, timeout=60)
    assert r.returncode == 0, r.stderr
    return r.stdout.strip()
