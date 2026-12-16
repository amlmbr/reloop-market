"""Mesure, pour N redémarrages de stock-service, le PREMIER appel gRPC d'inventaire vu des deux côtés : durée totale (passerelle -> repairs -> stock) et durée mesurée PAR stock-service
(métrique `reloop_grpc_server_requests_seconds_*`, de l'arrivée de l'appel à sa fin, jeton compris). Écrit une ligne JSON par redémarrage ; aucun jeton n'est écrit.
Usage : python repro_503_cote_serveur.py <N> [charge]   (charge = nombre de processus qui saturent le processeur pendant la mesure)"""
import json, re, subprocess, sys, time, multiprocessing
from pathlib import Path
import httpx

ROOT = Path(__file__).resolve().parents[4]
sys.path.insert(0, str(ROOT / "docs" / "evidence" / "recette-interfaces-et-assistants" / "anomalies"))
from repro_503_matrice import Probe, wait_ready, sh, STOCK  # noqa: E402

METHOD = "BatchGetAvailability"


def burn(stop_at):
    while time.time() < stop_at:
        sum(i * i for i in range(10_000))


def server_side():
    text = httpx.get("http://127.0.0.1:8002/actuator/prometheus", timeout=10).text
    out = {}
    for suffix in ("count", "sum", "max"):
        for line in text.splitlines():
            if line.startswith(f"reloop_grpc_server_requests_seconds_{suffix}{{") and METHOD in line and 'status="OK"' in line:
                out[suffix] = float(line.rsplit(" ", 1)[1])
    return out


def main():
    n = int(sys.argv[1]) if len(sys.argv) > 1 else 5
    load = int(sys.argv[2]) if len(sys.argv) > 2 else 0
    p = Probe()
    for i in range(n):
        procs = []
        if load:
            stop_at = time.time() + 90
            procs = [multiprocessing.Process(target=burn, args=(stop_at,)) for _ in range(load)]
            [x.start() for x in procs]
        sh("docker", "restart", STOCK)
        ready = wait_ready()
        before = server_side()
        row = p.call(f"premier appel après redémarrage {i + 1}")
        after = server_side()
        row2 = p.call(f"deuxième appel {i + 1}")
        after2 = server_side()
        print(json.dumps({"n": i + 1, "charge": load, "prêt_après_s": round(ready, 1), "premier_appel_total_s": row["durée_s"], "statut": row["statut"],
                          "premier_appel_côté_stock_s": round(after.get("sum", 0) - before.get("sum", 0), 3), "nb_appels_stock": after.get("count", 0) - before.get("count", 0),
                          "max_stock_s": after.get("max"), "deuxième_appel_total_s": row2["durée_s"], "deuxième_appel_côté_stock_s": round(after2.get("sum", 0) - after.get("sum", 0), 3)}, ensure_ascii=False), flush=True)
        [x.terminate() for x in procs]
        time.sleep(3)


if __name__ == "__main__":
    main()
