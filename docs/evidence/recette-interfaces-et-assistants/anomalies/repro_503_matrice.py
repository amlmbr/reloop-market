"""Reproduction ciblée du 503 intermittent repairs-service -> stock-service : latence du PREMIER appel `GET /v1/recommendations/basket` (qui appelle
`BatchGetAvailability` en gRPC) dans cinq situations : à froid, après redémarrage de stock, après inactivité, stock indisponible, après son retour.

Pour chaque appel : statut, durée, identifiant de corrélation, puis les lignes de journal de repairs-service et de stock-service qui portent cet identifiant
(appel annulé, lent, en échec côté serveur ; état du canal côté client). Aucun jeton n'est écrit.

Usage : python repro_503_matrice.py <scénario> [secondes]
  froid | apres-redemarrage | inactivite <s> | indisponible | retour | arret-court <s> | arret-brutal <s>
"""
from __future__ import annotations

import json
import subprocess
import sys
import time
import uuid
from pathlib import Path

import httpx

ROOT = Path(__file__).resolve().parents[4]
sys.path.insert(0, str(ROOT / "tests" / "integration" / "auth"))
import kc  # noqa: E402

GATEWAY = "http://127.0.0.1:18081"
STOCK, REPAIRS = "reloop-market-stock-service-1", "reloop-market-repairs-service-1"
CATALOG = "http://127.0.0.1:8004/v1/catalog/graphql"


def sh(*a: str, timeout: int = 180) -> str:
    r = subprocess.run(a, cwd=ROOT, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=timeout)
    return (r.stdout + r.stderr).strip()


def utc() -> str:
    return time.strftime("%H:%M:%S", time.gmtime())


def _summary(line: str) -> str:
    """Une ligne de journal JSON en « message (durée, raison) » ; une ligne non JSON est gardée telle quelle (tronquée)."""
    try:
        d = json.loads(line)
    except ValueError:
        return line[:200]
    extra = [f"{k}={d[k]}" for k in ("duration_ms", "reason", "event") if k in d]
    return (str(d.get("message", ""))[:160] + (" (" + ", ".join(extra) + ")" if extra else "")).strip()


class Probe:
    def __init__(self) -> None:
        pw = kc.seed_password()
        self.token = kc.login("reloop-customer-web", "customer.a", pw).access_token
        h = {"Authorization": f"Bearer {self.token}"}
        items = httpx.post(CATALOG, headers=h, timeout=30, json={"query": "{ products(filter:{lifecycle: PUBLISHED, status: ACTIVE}, sort: NAME_ASC, pageSize:100){ items{ productId priceCents } } }"}).json()["data"]["products"]["items"]
        self.pid = sorted(items, key=lambda p: -p["priceCents"])[0]["productId"]

    def call(self, label: str) -> dict:
        corr = f"repro-{uuid.uuid4().hex[:10]}"
        started_wall = time.time()
        s = time.monotonic()
        try:
            r = httpx.get(f"{GATEWAY}/v1/recommendations/basket", params={"product_ids": self.pid, "limit": 10}, timeout=30,
                          headers={"Authorization": f"Bearer {self.token}", "X-Correlation-Id": corr})
            status, body = r.status_code, r.text[:160]
        except httpx.HTTPError as e:
            status, body = -1, type(e).__name__
        dur = time.monotonic() - s
        time.sleep(0.5)
        since = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(started_wall - 2))
        lines = {}
        for name, container in (("repairs", REPAIRS), ("stock", STOCK)):
            out = sh("docker", "logs", "--since", since, container)
            lines[name] = [_summary(l) for l in out.splitlines() if corr in l]
        row = {"heure_utc": utc(), "étape": label, "statut": status, "durée_s": round(dur, 3), "corrélation": corr, "journal_repairs": lines["repairs"], "journal_stock": lines["stock"]}
        if status != 200:
            row["réponse"] = body
        print(json.dumps(row, ensure_ascii=False), flush=True)
        return row


def wait_ready(timeout: float = 180) -> float:
    s = time.monotonic()
    while time.monotonic() - s < timeout:
        try:
            if httpx.get("http://127.0.0.1:8002/actuator/health/readiness", timeout=3).status_code == 200:
                return time.monotonic() - s
        except httpx.HTTPError:
            pass
        time.sleep(0.3)
    raise SystemExit("stock-service non prêt")


def main() -> None:
    scenario = sys.argv[1]
    arg = float(sys.argv[2]) if len(sys.argv) > 2 else 0
    p = Probe()
    print(json.dumps({"scénario": scenario, "paramètre": arg, "début_utc": utc(), "ip_stock": sh("docker", "inspect", STOCK, "--format", "{{range .NetworkSettings.Networks}}{{.IPAddress}} {{end}}")}), flush=True)
    if scenario == "froid":                       # nouveau processus repairs-service = canal gRPC neuf
        sh("docker", "restart", REPAIRS)
        for _ in range(120):
            try:
                if httpx.get("http://127.0.0.1:8006/health/live", timeout=3).status_code == 200:
                    break
            except httpx.HTTPError:
                pass
            time.sleep(0.5)
        for i in range(3):
            p.call(f"appel {i + 1} après redémarrage de repairs-service")
    elif scenario == "apres-redemarrage":
        p.call("canal chaud, avant")
        sh("docker", "restart", STOCK)
        print(json.dumps({"prêt_après_s": round(wait_ready(), 1)}), flush=True)
        for i in range(3):
            p.call(f"appel {i + 1} dès que stock se dit prêt")
    elif scenario == "inactivite":
        p.call("canal chaud, avant")
        time.sleep(arg)
        for i in range(3):
            p.call(f"appel {i + 1} après {arg:g} s d'inactivité")
    elif scenario == "indisponible":
        p.call("canal chaud, avant")
        sh("docker", "stop", "-t", "3", STOCK)
        for i in range(4):
            p.call(f"appel {i + 1} stock arrêté (attendu : 503 « indisponible », jamais un stock nul)")
            time.sleep(2)
    elif scenario == "retour":
        sh("docker", "start", STOCK)
        print(json.dumps({"prêt_après_s": round(wait_ready(), 1)}), flush=True)
        for i in range(3):
            p.call(f"appel {i + 1} dès le retour de stock")
    elif scenario in ("arret-court", "arret-brutal"):
        p.call("canal chaud, avant")
        if scenario == "arret-court":
            sh("docker", "stop", "-t", "3", STOCK)
        else:
            sh("docker", "kill", STOCK)
        time.sleep(arg)
        sh("docker", "start", STOCK)
        print(json.dumps({"prêt_après_s": round(wait_ready(), 1), "ip_stock": sh("docker", "inspect", STOCK, "--format", "{{range .NetworkSettings.Networks}}{{.IPAddress}} {{end}}")}), flush=True)
        for i in range(3):
            p.call(f"appel {i + 1} après {scenario} de {arg:g} s")
    else:
        raise SystemExit(__doc__)


if __name__ == "__main__":
    main()
