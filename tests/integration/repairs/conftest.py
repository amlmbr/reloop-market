"""Tests boîte noire des exemplaires (stock-service) et des réparations (repairs-service) : conteneurs Compose RÉELS, vrai Keycloak,
vrai PostgreSQL, vrai catalogue. Prérequis : `docker compose --profile core up -d` (repairs-service fait partie du profil core)."""
import importlib.util
import os
import subprocess
import sys
import uuid
from pathlib import Path

import httpx
import pytest

ROOT = Path(__file__).resolve().parents[3]
for p in (ROOT / "tests" / "integration" / "auth", ROOT / "Backend" / "data" / "database"):
    sys.path.insert(0, str(p))

import kc  # noqa: E402
from common import pg_superuser  # noqa: E402
from run_guard import new_sku  # noqa: E402  (SKU marqué par l'identité de l'exécution : voir tests/run_guard.py)

# Les tests des services Java fournissent déjà l'accès au catalogue, la purge des données de test et les URL : on les réutilise.
_spec = importlib.util.spec_from_file_location("services_conftest", ROOT / "tests" / "integration" / "services" / "conftest.py")
services = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(services)

INVENTORY = services.INVENTORY
REPAIRS = f"http://127.0.0.1:{os.environ.get('REPAIRS_PORT', '8006')}"
GATEWAY = f"http://127.0.0.1:{os.environ.get('GATEWAY_PORT', '18081')}"
auth = services.auth


@pytest.fixture(scope="module")
def tokens():
    """Portée module : le jeton du compte de service ne vit que 5 minutes."""
    pw = kc.seed_password()
    out = {name: kc.login(client, user, pw).access_token for name, client, user in (
        ("admin", "reloop-admin-web", "admin.demo"), ("catalog_manager", "reloop-admin-web", "catalog.demo"), ("analyst", "reloop-admin-web", "analyst.demo"),
        ("logistics", "reloop-admin-web", "logistics.demo"), ("sales", "reloop-admin-web", "sales.demo"),
        ("customer", "reloop-customer-web", "customer.a"), ("customer_b", "reloop-customer-web", "customer.b"))}
    out["service_account"] = kc.service_token()["access_token"]
    return out


@pytest.fixture(scope="module", autouse=True)
def purge_around():
    services.purge_test_data()
    yield
    services.purge_test_data()


def sub_of(token: str) -> str:
    """Identifiant Keycloak (claim sub) d'un jeton : c'est l'acteur enregistré (le jeton d'accès ne porte volontairement pas le nom de connexion)."""
    import base64
    import json
    payload = token.split(".")[1]
    return json.loads(base64.urlsafe_b64decode(payload + "=" * (-len(payload) % 4)))["sub"]


def docker(*args: str) -> subprocess.CompletedProcess:
    return subprocess.run(["docker", *args], capture_output=True, text=True, timeout=180)


def new_model() -> str:
    return f"Machine Test {uuid.uuid4().hex[:8].upper()}"


def make_product(tokens, name: str, price: int, models=(), category: str = "PUMP") -> int:
    """Produit publié avec ses compatibilités documentées [(modèle, validé)]. Aucun stock : le stock vient des exemplaires certifiés."""
    sku = new_sku("REP")
    pump = {"voltage": 230, "flow_rate": 150, "pressure": 15, "dimensions": {"length_mm": 100}}
    if category == "MOTOR":
        pump = {**pump, "power_w": 300, "rotation_speed_rpm": 3000}      # attributs exigés par le catalogue pour un moteur
    compat = [{"equipmentModel": m, "validated": v, "source": "constructeur" if v else None} for m, v in models]
    r = httpx.post(services.CATALOG, json={"query": "mutation($i: CreateProductInput!){ createProduct(input:$i){ productId } }",
                                           "variables": {"i": {"sku": sku, "name": name, "category": category, "priceCents": price, "attributes": pump,
                                                               "compatibility": compat, "publish": True}}}, headers=auth(tokens["catalog_manager"]), timeout=30)
    body = r.json()
    assert "errors" not in body, body
    return body["data"]["createProduct"]["productId"]


def receive_unit(tokens, pid: int, serial: str | None = None, wh: int = 3, role: str = "logistics") -> dict:
    r = httpx.post(f"{INVENTORY}/v1/inventory/units", json={"product_id": pid, "warehouse_id": wh, "serial_number": serial or f"SN-{uuid.uuid4().hex[:10].upper()}", "origin": "test"},
                   headers=auth(tokens[role]), timeout=30)
    assert r.status_code == 201, r.text
    return r.json()


def check(tokens, unit_id: str, result="PASS", grade="A", kind="FUNCTIONAL", role="logistics") -> httpx.Response:
    body = {"check_type": kind, "result": result, **({"grade": grade} if result == "PASS" else {})}
    return httpx.post(f"{INVENTORY}/v1/inventory/units/{unit_id}/quality-checks", json=body, headers=auth(tokens[role]), timeout=30)


def certified_unit(tokens, pid: int, grade="A", **kw) -> dict:
    u = receive_unit(tokens, pid, **kw)
    r = check(tokens, u["id"], "PASS", grade)
    assert r.status_code == 201, r.text
    return r.json()


def unit(tokens, unit_id: str) -> dict:
    r = httpx.get(f"{INVENTORY}/v1/inventory/units/{unit_id}", headers=auth(tokens["service_account"]), timeout=30)
    assert r.status_code == 200, r.text
    return r.json()


def stock(tokens, pid: int, wh: int = 3) -> dict | None:
    r = httpx.get(f"{INVENTORY}/v1/inventory", params={"product_id": pid, "warehouse_id": wh}, headers=auth(tokens["admin"]), timeout=30)
    items = r.json()["items"]
    return items[0] if items else None


def create_repair(tokens, role: str, model: str, symptom="Fuite au niveau de la pompe", key: str | None = None, **extra) -> httpx.Response:
    return httpx.post(f"{REPAIRS}/v1/repairs", json={"equipment_model": model, "symptom": symptom, **extra},
                      headers={**auth(tokens[role]), "Idempotency-Key": key or f"t-{uuid.uuid4().hex}"}, timeout=60)


def repair(tokens, role: str, rid: str) -> httpx.Response:
    return httpx.get(f"{REPAIRS}/v1/repairs/{rid}", headers=auth(tokens[role]), timeout=30)


def accept(tokens, role: str, rid: str, pid: str, key: str | None = None) -> httpx.Response:
    return httpx.post(f"{REPAIRS}/v1/repairs/{rid}/proposals/{pid}/accept", headers={**auth(tokens[role]), "Idempotency-Key": key or f"a-{uuid.uuid4().hex}"}, timeout=60)


def post(tokens, role: str, path: str, **kw) -> httpx.Response:
    return httpx.post(f"{REPAIRS}{path}", headers=auth(tokens[role]), timeout=60, **kw)


def su_query(sql: str, params=None):
    with pg_superuser() as c:
        c.autocommit = True
        return c.execute(sql, params).fetchall()
