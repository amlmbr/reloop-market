"""Sonde : latence des premiers appels /v1/recommendations/basket après un redémarrage de stock-service (lecture seule).
Usage : python sonde_premier_appel_inventaire.py <secondes_d_attente_apres_healthy> [nb_appels]"""
import subprocess, sys, time, json
from pathlib import Path
import httpx

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / "tests" / "integration" / "auth"))
import kc  # noqa: E402

wait = float(sys.argv[1]) if len(sys.argv) > 1 else 0
calls = int(sys.argv[2]) if len(sys.argv) > 2 else 8
pw = kc.seed_password()
tok = kc.login("reloop-customer-web", "customer.a", pw).access_token
H = {"Authorization": f"Bearer {tok}"}
GATEWAY = "http://127.0.0.1:18081"
CATALOG = "http://127.0.0.1:8004/v1/catalog/graphql"
prods = httpx.post(CATALOG, headers=H, timeout=30, json={"query": "{ products(filter:{lifecycle: PUBLISHED, status: ACTIVE}, sort: NAME_ASC, pageSize:100){ items{ productId priceCents } } }"}).json()["data"]["products"]["items"]
pid = sorted(prods, key=lambda p: -p["priceCents"])[0]["productId"]

def sh(*a):
    return subprocess.run(a, cwd=ROOT, capture_output=True, text=True).stdout.strip()

t0 = time.time()
ip = lambda: sh("docker", "inspect", "reloop-market-stock-service-1", "--format", "{{range .NetworkSettings.Networks}}{{.IPAddress}} {{end}}")
ip0 = ip()
if len(sys.argv) > 3 and sys.argv[3] == "stopstart":
    sh("docker", "compose", "stop", "stock-service")
    time.sleep(float(sys.argv[4]) if len(sys.argv) > 4 else 5)
    sh("docker", "compose", "start", "stock-service")
else:
    sh("docker", "compose", "restart", "stock-service")
while "healthy" != sh("docker", "inspect", "reloop-market-stock-service-1", "--format", "{{.State.Health.Status}}"):
    time.sleep(0.5)
healthy_after = time.time() - t0
time.sleep(wait)
out = []
for i in range(calls):
    s = time.time()
    r = httpx.get(f"{GATEWAY}/v1/recommendations/basket", params={"product_ids": pid, "limit": 10}, headers=H, timeout=60)
    out.append((i, r.status_code, round(time.time() - s, 3)))
print(json.dumps({"ip_before": ip0, "ip_after": ip(), "healthy_after_s": round(healthy_after, 1), "wait_s": wait, "calls": out}))
