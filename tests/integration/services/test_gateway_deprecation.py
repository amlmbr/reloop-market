"""Deprecation / Sunset / Link et arrêt à la date (410) sur la passerelle NGINX réelle. Le mécanisme est prouvé sur une seconde passerelle
jetable, identique, à qui l'on monte une liste de test : /v1/warehouses dépréciée mais encore servie, /v1/availability déjà arrêtée."""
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
map "$time_iso8601 $request_uri" $reloop_retired { default ""; "~^20(2[6-9]|[3-9]\d)\S* /v1/availability(/|\?|$)" "1"; }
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


def test_after_its_date_a_route_answers_410_and_nothing_reaches_the_service(side_gateway, tokens):
    for headers in (auth(tokens["logistics"]), {}):
        gone = httpx.get(f"{side_gateway}/v1/availability?product_ids=1", headers=headers, timeout=20)
        assert gone.status_code == 410 and gone.json()["code"] == "GONE", gone.text
        assert gone.headers["content-type"].startswith("application/problem+json") and gone.headers["x-correlation-id"]
    assert httpx.get(f"{MAIN}/v1/availability?product_ids=1", headers=auth(tokens["logistics"]), timeout=20).status_code == 200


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


def test_the_retired_route_answers_410_on_the_running_gateway_and_names_its_successor(tokens):
    for headers in ({}, auth(tokens["admin"])):
        old = httpx.post("http://127.0.0.1:18081/v1/assistant/local/probe", headers=headers, timeout=15)
        assert old.status_code == 410 and old.json()["code"] == "GONE", old.text
        assert old.headers["deprecation"] == "@1796601600" and old.headers["sunset"] == "Tue, 08 Dec 2026 00:00:00 GMT"
        assert old.headers["link"] == '</v1/assistant/providers/local/probe>; rel="successor-version"'
    new = httpx.post("http://127.0.0.1:18081/v1/assistant/providers/local/probe", timeout=15)
    assert new.status_code == 401 and "deprecation" not in new.headers and "sunset" not in new.headers
