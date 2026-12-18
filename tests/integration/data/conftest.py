"""Tests boîte noire de la plateforme de données : Kafka, relais d'outbox, Spark, Delta sur MinIO, PostgreSQL analytics, insights-service.
Prérequis : `docker compose --profile core --profile data up -d` (les conteneurs sont RÉELS ; rien n'est simulé)."""
import importlib.util
import json
import os
import subprocess
import sys
import time
import uuid
from pathlib import Path

import httpx
import pytest
from confluent_kafka.admin import AdminClient
from deltalake import DeltaTable

ROOT = Path(__file__).resolve().parents[3]
for p in (ROOT / "tests" / "integration" / "auth", ROOT / "Backend" / "data" / "database"):
    sys.path.insert(0, str(p))

import kc  # noqa: E402
from common import pg_connect, pg_superuser  # noqa: E402
from http_checks import TokenBook
from run_guard import new_sku  # noqa: E402  (SKU marqué par l'identité de l'exécution : voir tests/run_guard.py)

GENERATOR = ROOT / "Backend" / "data" / "event-generator" / "generate.py"
KAFKA = f"127.0.0.1:{os.environ.get('KAFKA_EXTERNAL_PORT', '19092')}"
MINIO = f"http://127.0.0.1:{os.environ.get('MINIO_API_PORT', '19000')}"
GATEWAY = f"http://127.0.0.1:{os.environ.get('GATEWAY_PORT', '18081')}"
COMPOSE = ["docker", "compose", "--profile", "core", "--profile", "data"]
PROJECT = "reloop-market"

# Les tests des services (Java) fournissent déjà la création de produit/stock/commande : on charge leur conftest sous un autre nom.
_spec = importlib.util.spec_from_file_location("services_conftest", ROOT / "tests" / "integration" / "services" / "conftest.py")
services = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(services)


def storage_options() -> dict:
    return {"AWS_ENDPOINT_URL": MINIO, "AWS_ACCESS_KEY_ID": os.environ["MINIO_SPARK_ACCESS_KEY"], "AWS_SECRET_ACCESS_KEY": os.environ["MINIO_SPARK_SECRET_KEY"],
            "AWS_REGION": "us-east-1", "AWS_ALLOW_HTTP": "true", "AWS_S3_ALLOW_UNSAFE_RENAME": "true"}


def table(bucket: str, name: str) -> list[dict]:
    """Contenu d'une table Delta (petit volume) en liste de dictionnaires."""
    return DeltaTable(f"s3://{bucket}/{name}", storage_options=storage_options()).to_pyarrow_table().to_pylist()


def delta(bucket: str, name: str) -> DeltaTable:
    return DeltaTable(f"s3://{bucket}/{name}", storage_options=storage_options())


MAX_SUSPENSION_CREDIT = 14 * 3600   # plafond du temps de veille crédité à UNE attente : au-delà, la limite redevient stricte (jamais d'attente sans fin)
SUSPENSION_SECONDS = 30      # un `sleep(interval)` qui dure plus de `interval` + 30 s n'est pas un test lent : le poste (donc la machine virtuelle de Docker) était en veille


def wait_until(fn, timeout=120, interval=2.0, what="condition"):
    """Attend qu'une condition devienne vraie. Le temps passé en VEILLE par le poste n'est pas décompté : pendant la veille, Prometheus, Grafana, Kafka, etc. sont gelés et rien n'avance,
    donc un délai écoulé « au réveil » ne dit rien du produit (constaté : une passe de 11 h 03 dont la veille a fait échouer un test de panne). Les assertions métier restent entières ;
    une veille est signalée dans la sortie du test. Deux limites explicites : le délai `timeout` est entièrement compté hors veille (un service réellement bloqué alors que le poste
    est éveillé échoue au bout de `timeout`, sans aucun crédit), et le temps de veille crédité est plafonné à MAX_SUSPENSION_CREDIT par attente."""
    deadline = time.time() + timeout
    suspended = 0.0
    last = None
    while time.time() < deadline:
        last = fn()
        if last:
            return last
        before = time.time()
        time.sleep(interval)
        overslept = time.time() - before - interval
        credit = min(overslept, MAX_SUSPENSION_CREDIT - suspended) if overslept > SUSPENSION_SECONDS else 0
        if credit > 0:
            suspended += credit
            deadline += credit
            print(f"\nveille du poste détectée pendant l'attente « {what} » : {credit:.0f} s non décomptées")
    raise AssertionError(f"délai dépassé ({timeout} s{f', hors veille du poste {suspended:.0f} s' if suspended else ''}) : {what} (dernier résultat : {str(last)[:200]})")


def generate(*args: str) -> dict:
    out = subprocess.run([sys.executable, str(GENERATOR), "--bootstrap", KAFKA, *args], capture_output=True, text=True, timeout=120)
    assert out.returncode == 0, out.stderr
    return json.loads(out.stdout.strip().splitlines()[-1])


def docker(*args: str, check=True) -> subprocess.CompletedProcess:
    return subprocess.run(["docker", *args], capture_output=True, text=True, timeout=180, check=check)


def analytics(sql: str, params=None):
    with pg_connect("analytics_owner") as c:
        return c.execute(sql, params).fetchall()


def curated_for(run_id: str) -> list[dict]:
    return [r for r in table("curated", "events") if (r["correlation_id"] or "").startswith(f"gen-{run_id}-")]


def quarantine_for(run_id: str) -> list[dict]:
    """Lignes de quarantaine d'une exécution du générateur. Un message ILLISIBLE ne garde plus aucun contenu (politique du chantier 1 de l'audit : longueur et empreinte à clé seulement) : on le reconnaît
    par l'empreinte du message mal formé connu du générateur (`generate.py`, type « json »), recalculée avec la clé du pipeline."""
    sys.path.insert(0, str(ROOT / "Backend" / "data" / "streaming"))
    import pseudonym
    malformed = json.loads(pseudonym.redact_unreadable(f'{{"event_id":"{run_id}-malformed", "event_type": "order.created", '))["keyed_digest"]
    return [r for r in table("staging", "quarantine") if run_id in (r["value"] or "") or malformed in (r["value"] or "")]


@pytest.fixture()  # fonction : le jeton du compte de service ne vit que 5 min et ce module dure plus de 10 min
def tokens():
    pw = kc.seed_password()
    login = lambda client, user: (lambda: kc.login(client, user, pw).access_token)      # redemandé par TokenBook si le jeton est expiré
    return TokenBook({"admin": login("reloop-admin-web", "admin.demo"), "analyst": login("reloop-admin-web", "analyst.demo"), "sales": login("reloop-admin-web", "sales.demo"),
                      "customer": login("reloop-customer-web", "customer.a"), "catalog_manager": login("reloop-admin-web", "catalog.demo"),
                      "service_account": lambda: kc.service_token()["access_token"]})


@pytest.fixture(scope="session")
def kafka_admin():
    return AdminClient({"bootstrap.servers": KAFKA})


def make_product(tokens, name, price, stock) -> int:
    """Produit publié + stock dans l'entrepôt 3 (mêmes appels que les tests des services)."""
    sku = new_sku("DATA")
    pump = {"voltage": 230, "flow_rate": 150, "pressure": 15, "dimensions": {"length_mm": 100}}
    r = httpx.post(services.CATALOG, json={"query": "mutation($i: CreateProductInput!){ createProduct(input:$i){ productId } }",
                                           "variables": {"i": {"sku": sku, "name": name, "category": "PUMP", "priceCents": price, "attributes": pump, "publish": True}}},
                   headers=services.auth(tokens["catalog_manager"]), timeout=30)
    pid = r.json()["data"]["createProduct"]["productId"]
    httpx.post(f"{services.INVENTORY}/v1/inventory", json={"product_id": pid, "warehouse_id": 3, "quantity": stock},
               headers={**services.auth(tokens["service_account"]), "Idempotency-Key": "data-" + uuid.uuid4().hex}, timeout=30).raise_for_status()
    return pid


def place_order(tokens, product_id, qty=1) -> dict:
    r = httpx.post(f"{services.ORDERS}/v1/orders", json={"items": [{"product_id": product_id, "quantity": qty}]},
                   headers={**services.auth(tokens["customer"]), "Idempotency-Key": "data-" + uuid.uuid4().hex}, timeout=60)
    r.raise_for_status()
    return r.json()


@pytest.fixture(scope="module", autouse=True)
def purge_around():
    services.purge_test_data()
    yield
    services.purge_test_data()
