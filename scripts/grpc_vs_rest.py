#!/usr/bin/env python3
"""Mesure REST contre gRPC pour la lecture des exemplaires certifiés, sur la pile Compose réelle.

La mesure tourne DANS le conteneur repairs-service (même réseau Docker que le client de production) avec son propre compte de service.
Deux comparaisons, à ne pas confondre :
  - 1 produit  : effet du protocole seul (un appel REST contre un appel gRPC) ;
  - N produits : effet protocole + regroupement (N appels REST successifs, comme avant, contre un appel gRPC).

    python scripts/grpc_vs_rest.py            # écrit aussi docs/evidence/grpc-vs-rest-<date>.txt
"""
from __future__ import annotations

import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
CONTAINER = "reloop-market-repairs-service-1"

PROBE = """
import statistics, time
from app.clients.neighbours import Neighbours
from app.core.config import get_settings

n = Neighbours(get_settings())
ids = sorted(p["productId"] for p in n.products())[:100]

def rest(batch):
    for pid in batch:
        r = n._call("GET", f"{n.s.inventory_url}/v1/inventory/units", params={"product_id": pid, "status": "IN_STOCK", "page_size": 100})
        assert r.status_code == 200, r.status_code
        r.json()

def grpc_call(batch):
    n.certified_units(batch)

def measure(fn, batch, rounds):
    for _ in range(5):
        fn(batch)
    samples = []
    for _ in range(rounds):
        start = time.perf_counter()
        fn(batch)
        samples.append((time.perf_counter() - start) * 1000)
    samples.sort()
    return statistics.median(samples), samples[int(0.95 * (len(samples) - 1))]

print("produits | méthode | médiane (ms) | p95 (ms) | appels réseau")
for size, rounds in ((1, 200), (40, 50), (len(ids), 30)):
    batch = ids[:size]
    for name, fn, calls in (("REST", rest, size), ("gRPC", grpc_call, 1)):
        median, p95 = measure(fn, batch, rounds)
        print(f"{size:8d} | {name:7s} | {median:12.1f} | {p95:8.1f} | {calls}")
"""


def main() -> int:
    r = subprocess.run(["docker", "exec", "-i", CONTAINER, "python", "-"], input=PROBE, capture_output=True, text=True, encoding="utf-8", timeout=600)
    if r.returncode != 0:
        print(r.stderr[-2000:], file=sys.stderr)
        return r.returncode
    now = datetime.now(timezone.utc)
    head = (f"Mesure REST / gRPC du {now:%Y-%m-%d %H:%M} UTC — pile Compose locale, un seul client séquentiel, données de développement.\n"
            "Ordres de grandeur d'un poste de travail, pas un test de charge.\n\n")
    out = head + r.stdout
    print(out)
    target = ROOT / "docs" / "evidence" / f"grpc-vs-rest-{now:%Y%m%d}.txt"
    target.write_text(out, encoding="utf-8")
    print(f"écrit : {target.relative_to(ROOT)}")
    return 0


if __name__ == "__main__":
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    raise SystemExit(main())
