"""« Black Friday » : beaucoup de commandes en même temps sur un service mis à l'échelle (plusieurs instances derrière le répartiteur).

Garanties vérifiées : jamais plus de commandes payées que de pièces en stock (pas de survente), aucune réponse 5xx, toutes les commandes arrivent à un état final,
et plusieurs instances ont réellement servi les demandes. Sans la configuration à plusieurs instances, ces tests sont ignorés (et le disent).

    REPLICAS=4 docker compose -f docker-compose.yml -f docker-compose.replicas.yml --profile core --profile data up -d --wait
    python -m pytest tests/replicas/test_black_friday.py -v
"""
import subprocess
import sys
import time
import uuid
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import httpx
import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "Backend" / "data" / "database"))
sys.path.insert(0, str(ROOT / "tests" / "integration" / "services"))
# Plusieurs dossiers de tests ont un `conftest.py` : on s'assure d'importer celui des services (et de ne pas laisser un autre déjà en cache).
sys.modules.pop("conftest", None)
from conftest import ORDERS, auth, tokens  # noqa: E402,F401  (fixture `tokens`)
from test_orders_service import make_product  # noqa: E402,F401  (fixture)
from common import pg_superuser  # noqa: E402

pytestmark = pytest.mark.integration
COMPOSE = ["docker", "compose", "-f", "docker-compose.yml", "-f", "docker-compose.replicas.yml", "--profile", "core", "--profile", "data"]
STOCK, ORDERS_SENT = 12, 60


def containers(service: str) -> list[str]:
    out = subprocess.run([*COMPOSE, "ps", "-q", service], cwd=ROOT, capture_output=True, text=True, encoding="utf-8", timeout=120)
    return out.stdout.split()


@pytest.fixture(scope="module", autouse=True)
def scaled():
    if not containers("replica-balancer"):
        pytest.skip("configuration à plusieurs instances non démarrée (voir l'en-tête de ce fichier)")
    if len(containers("orders-service")) < 2:
        pytest.skip("une seule instance de orders-service : rien à répartir")


RETRIES: list[int] = []     # une entrée par réponse 503 « réessayez avec la même Idempotency-Key » reçue pendant la rafale


def place(token: str, product_id: int) -> httpx.Response:
    """Un client qui suit le contrat de l'API : sur 503 (catalogue momentanément saturé), il rejoue la MÊME demande avec la MÊME Idempotency-Key. Chaque 503 est comptée et rapportée."""
    key = uuid.uuid4().hex
    for attempt in range(6):
        r = httpx.post(f"{ORDERS}/v1/orders", json={"items": [{"product_id": product_id, "quantity": 1}]}, headers={**auth(token), "Idempotency-Key": key}, timeout=120)
        if r.status_code != 503:
            return r
        RETRIES.append(attempt)
        time.sleep(0.5 * (attempt + 1))
    return r


def test_a_rush_of_orders_never_sells_more_than_the_stock_and_uses_every_instance(tokens, make_product):
    pid = make_product(stock=STOCK)
    t0 = time.monotonic()
    with ThreadPoolExecutor(ORDERS_SENT) as pool:
        answers = list(pool.map(lambda i: place(tokens["customer" if i % 2 else "customer_b"], pid), range(ORDERS_SENT)))
    elapsed = time.monotonic() - t0
    codes = sorted(a.status_code for a in answers)
    assert codes[-1] < 500, [(a.status_code, a.text[:200]) for a in answers if a.status_code >= 500][:2]   # aucune 5xx après les rejeux autorisés par le contrat
    assert len(RETRIES) <= ORDERS_SENT // 5, f"trop de réponses 503 pendant la rafale : {len(RETRIES)} pour {ORDERS_SENT} commandes"
    created = [a.json() for a in answers if a.status_code == 201]
    assert len(created) == ORDERS_SENT, "chaque demande a une réponse métier (commande créée, éventuellement annulée faute de stock)"

    end = time.monotonic() + 90                                       # les commandes en cours de traitement finissent
    final = {"PAID", "CANCELLED", "PAYMENT_FAILED"}
    while time.monotonic() < end:
        with pg_superuser() as c:
            rows = c.execute("SELECT status, count(*) FROM orders.orders o JOIN orders.order_items i ON i.order_id = o.id WHERE i.product_id = %s GROUP BY status", (pid,)).fetchall()
        by_status = dict(rows)
        if set(by_status) <= final:
            break
        time.sleep(2)
    assert set(by_status) <= final, f"commandes non terminées : {by_status}"
    assert by_status.get("PAID", 0) <= STOCK, f"survente : {by_status.get('PAID')} commandes payées pour {STOCK} pièces"
    assert by_status.get("PAID", 0) == STOCK, f"stock non épuisé alors que la demande le dépassait : {by_status}"
    with pg_superuser() as c:
        on_hand, reserved = c.execute("SELECT quantity_on_hand, quantity_reserved FROM inventory.stock WHERE product_id = %s", (pid,)).fetchone()
    assert on_hand >= 0 and reserved >= 0 and reserved <= on_hand

    log = subprocess.run([*COMPOSE, "logs", "--no-log-prefix", "--tail", "4000", "replica-balancer"], cwd=ROOT, capture_output=True, text=True, encoding="utf-8", timeout=120).stdout
    served = {p[1] for p in (line.split() for line in log.splitlines()) if len(p) >= 4 and p[0] == "8001"}
    assert len(served) >= 2, f"une seule instance a servi : {served}"
    print(f"\nBlack Friday : {ORDERS_SENT} commandes / {STOCK} pièces en {elapsed:.1f} s ; payées {by_status.get('PAID', 0)}, refusées {by_status.get('CANCELLED', 0) + by_status.get('PAYMENT_FAILED', 0)} ; instances ayant servi : {len(served)} ; réponses 503 rejouées avec la même clé : {len(RETRIES)}")
