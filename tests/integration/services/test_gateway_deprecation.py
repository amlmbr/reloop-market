"""Deprecation / Sunset / Link sur la passerelle NGINX réelle. Aucune route /v1 n'est dépréciée : le mécanisme est prouvé sur une seconde
passerelle jetable, identique, à qui l'on monte une liste de test qui déprécie /v1/warehouses."""
import subprocess
import tempfile
import time
import uuid
from pathlib import Path

import httpx
import pytest

from conftest import ORDERS, auth

ROOT = Path(__file__).resolve().parents[3]
MAIN = "http://127.0.0.1:18081"
PORT = 18099
SIDE = f"http://127.0.0.1:{PORT}"
HEADERS = ("Deprecation", "Sunset", "Link")
TEST_LIST = r'''map $request_uri $reloop_deprecation { default ""; ~^/v1/warehouses(/|\?|$) "@1798761599"; }
map $request_uri $reloop_sunset      { default ""; ~^/v1/warehouses(/|\?|$) "Thu, 31 Dec 2027 23:59:59 GMT"; }
map $request_uri $reloop_successor   { default ""; ~^/v1/warehouses(/|\?|$) "</v2/warehouses>; rel=\"successor-version\""; }
'''


@pytest.fixture(scope="module")
def side_gateway():
    conf = Path(tempfile.gettempdir()) / f"reloop-deprecations-{uuid.uuid4().hex[:8]}.conf"   # un fichier simple : monté tel quel par Docker
    conf.write_text(TEST_LIST, encoding="utf-8", newline="\n")
    name = f"reloop-gw-deprecation-{uuid.uuid4().hex[:6]}"
    started = subprocess.run(["docker", "compose", "--profile", "core", "run", "-d", "--no-deps", "--name", name, "-p", f"127.0.0.1:{PORT}:8080",
                              "-v", f"{conf}:/etc/nginx/reloop/deprecations.conf:ro", "api-gateway"], cwd=ROOT, capture_output=True, text=True, encoding="utf-8", timeout=180)
    assert started.returncode == 0, started.stderr[-1500:]
    try:
        for _ in range(40):
            try:
                if httpx.get(f"{SIDE}/actuator/health/readiness", timeout=3).status_code == 200:
                    break
            except httpx.HTTPError:
                pass
            time.sleep(1)
        else:
            raise AssertionError(subprocess.run(["docker", "logs", "--tail", "30", name], capture_output=True, text=True).stderr)
        yield SIDE
    finally:
        subprocess.run(["docker", "rm", "-f", name], capture_output=True, timeout=60)
        conf.unlink(missing_ok=True)


def test_a_deprecated_route_announces_it_on_success_and_on_errors(side_gateway, tokens):
    ok = httpx.get(f"{side_gateway}/v1/warehouses", headers=auth(tokens["logistics"]), timeout=20)
    refused = httpx.get(f"{side_gateway}/v1/warehouses", timeout=20)
    assert ok.status_code == 200 and refused.status_code == 401
    for r in (ok, refused):
        assert r.headers["Deprecation"] == "@1798761599"
        assert r.headers["Sunset"] == "Thu, 31 Dec 2027 23:59:59 GMT"
        assert r.headers["Link"] == '</v2/warehouses>; rel="successor-version"'


def test_other_routes_and_the_real_gateway_announce_nothing(side_gateway, tokens):
    other = httpx.get(f"{side_gateway}/v1/orders?page_size=1", headers=auth(tokens["sales"]), timeout=20)
    real = httpx.get(f"{MAIN}/v1/warehouses", headers=auth(tokens["logistics"]), timeout=20)
    assert other.status_code == 200 and real.status_code == 200
    for r in (other, real):
        assert not [h for h in HEADERS if h in r.headers], dict(r.headers)


def test_location_crosses_the_gateway_unchanged(tokens):
    body = {"company_name": "Atelier Test Gateway", "email": f"gw-{uuid.uuid4().hex[:12]}@example.invalid"}
    created = httpx.post(f"{MAIN}/v1/customers", json=body, headers=auth(tokens["sales"]), timeout=20)
    assert created.status_code == 201, created.text
    assert created.headers["Location"] == f"/v1/customers/{created.json()['id']}"
    seen = httpx.get(MAIN + created.headers["Location"], headers=auth(tokens["sales"]), timeout=20)
    direct = httpx.get(ORDERS + created.headers["Location"], headers=auth(tokens["sales"]), timeout=20)
    assert seen.status_code == 200 and seen.json() == direct.json()


def test_the_really_deprecated_route_announces_its_end_on_the_running_gateway():
    """Sans jeton (401) : les en-têtes sont posés par la gateway et aucune sonde n'est lancée."""
    old = httpx.post("http://127.0.0.1:18081/v1/assistant/local/probe", timeout=15)
    assert old.status_code == 401
    assert old.headers["deprecation"] == "@1796601600" and old.headers["sunset"] == "Mon, 07 Jun 2027 00:00:00 GMT"
    assert old.headers["link"] == '</v1/assistant/providers/local/probe>; rel="successor-version"'
    new = httpx.post("http://127.0.0.1:18081/v1/assistant/providers/local/probe", timeout=15)
    assert new.status_code == 401 and "deprecation" not in new.headers and "sunset" not in new.headers
