#!/usr/bin/env python3
"""Mesure SÉPARÉMENT les quatre phases d'une panne de service : arrêt, détection par Prometheus, alerte Grafana, retour du service.

Même scénario que tests/integration/data/test_observability.py (payment-service arrêté puis redémarré), mais chaque phase est chronométrée à la seconde.
Lecture seule côté mesures ; seul `payment-service` est arrêté puis redémarré (toujours redémarré, même en cas d'erreur).
Aucun secret affiché : l'identifiant et le mot de passe de Grafana sont lus dans `.env` et servent uniquement à l'appel d'API.

    python scripts/measure_service_outage.py            # une répétition
    python scripts/measure_service_outage.py 3          # trois répétitions

Sortie : une ligne JSON par répétition (durées en secondes) puis un résumé. Un écart entre l'horloge murale et l'horloge monotone révèle une veille du poste pendant la mesure.
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
import time
from pathlib import Path

import httpx

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "Backend" / "data" / "database"))
from common import env  # noqa: E402  (lit .env sans jamais l'afficher)

SERVICE, CONTAINER, PORT = "payment-service", "reloop-market-payment-service-1", 8003
PROM = f"http://127.0.0.1:{os.environ.get('PROMETHEUS_PORT', '19090')}"
GRAFANA = f"http://127.0.0.1:{os.environ.get('GRAFANA_PORT', '13000')}"
RULE = "reloop-service-down"


def docker(*args: str) -> subprocess.CompletedProcess:
    return subprocess.run(["docker", *args], capture_output=True, text=True, timeout=180)


def up_value() -> str | None:
    r = httpx.get(f"{PROM}/api/v1/query", params={"query": f'up{{service="{SERVICE}"}}'}, timeout=10).json()["data"]["result"]
    return r[0]["value"][1] if r else None


def alert_state(auth) -> str:
    groups = httpx.get(f"{GRAFANA}/api/prometheus/grafana/api/v1/rules", auth=auth, timeout=15).json()["data"]["groups"]
    return next((r["state"] for g in groups for r in g["rules"] if r.get("uid") == RULE), "absent")


def ready() -> bool:
    try:
        return httpx.get(f"http://127.0.0.1:{PORT}/actuator/health/readiness", timeout=3).status_code == 200
    except httpx.HTTPError:
        return False


def wait(fn, limit: float, step: float):
    """Retourne le temps (monotone) écoulé quand `fn()` devient vrai, ou None au-delà de la limite."""
    t0 = time.monotonic()
    while time.monotonic() - t0 < limit:
        if fn():
            return time.monotonic() - t0
        time.sleep(step)
    return None


def once(auth) -> dict:
    out: dict = {}
    wall0, mono0 = time.time(), time.monotonic()
    try:
        t = time.monotonic()
        stopped = docker("stop", "-t", "3", CONTAINER)
        out["1_arret_docker_s"] = round(time.monotonic() - t, 1)
        assert stopped.returncode == 0, stopped.stderr
        t_stop = time.monotonic()
        out["2_detection_prometheus_s"] = _round(wait(lambda: up_value() == "0", 120, 1))
        seen = {}
        t_graf = time.monotonic()
        while time.monotonic() - t_graf < 180:
            state = alert_state(auth)
            seen.setdefault(state, round(time.monotonic() - t_stop, 1))      # premier instant (depuis l'arrêt) où chaque état est observé
            if state in ("firing", "alerting"):
                break
            time.sleep(1)
        out["3_etats_alerte_grafana_depuis_arret_s"] = seen
    finally:
        t_start = time.monotonic()
        docker("start", CONTAINER)
        ready_after = wait(ready, 180, 1)
        out["4a_pret_apres_demarrage_s"] = _round(ready_after)
        up_after = wait(lambda: up_value() == "1", 180, 1)
        out["4b_prometheus_up_apres_demarrage_s"] = None if up_after is None else round(time.monotonic() - t_start, 1)
        resolved = wait(lambda: alert_state(auth) in ("normal", "inactive"), 180, 1)
        out["4c_alerte_resolue_apres_demarrage_s"] = None if resolved is None else round(time.monotonic() - t_start, 1)
    wall, mono = time.time() - wall0, time.monotonic() - mono0
    out["total_s"] = round(mono, 1)
    out["veille_du_poste_s"] = round(max(0.0, wall - mono), 1)                  # horloge murale - horloge monotone : non nul seulement si le poste a dormi
    return out


def _round(v):
    return None if v is None else round(v, 1)


if __name__ == "__main__":
    runs = int(sys.argv[1]) if len(sys.argv) > 1 else 1
    auth = (os.environ.get("GRAFANA_ADMIN_USER") or env("GRAFANA_ADMIN_USER"), os.environ.get("GRAFANA_ADMIN_PASSWORD") or env("GRAFANA_ADMIN_PASSWORD"))
    results = []
    for i in range(runs):
        print(f"répétition {i + 1}/{runs}", flush=True)
        r = once(auth)
        results.append(r)
        print(json.dumps(r, ensure_ascii=False), flush=True)
    print("RESUME", json.dumps({k: [r[k] for r in results] for k in results[0] if not isinstance(results[0][k], dict)}, ensure_ascii=False))
