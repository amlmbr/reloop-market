#!/usr/bin/env python3
"""Rapport de comparaison avant / après JPA, à partir des deux mesures de scripts/iso_inspect.py (même cliché de données, mêmes parcours, mêmes conditions).

    python scripts/iso_report.py reference-jdbcclient jpa-4416498 > docs/evidence/migration-jpa-20261215/inspection/RAPPORT-tableaux.md

N'affiche QUE des mesures. Aucune conclusion de gain ou de régression n'y est écrite : les écarts de nombre d'instructions sont des faits comptés ; les écarts de durée HTTP,
mesurés sur 5 passes d'un poste partagé, sont indicatifs (dispersion donnée) et ne sont pas qualifiés.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

OUT = Path(__file__).resolve().parent.parent / "docs" / "evidence" / "migration-jpa-20261215" / "inspection"
if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")


def load(name: str) -> dict:
    return json.loads((OUT / f"{name}.json").read_text(encoding="utf-8"))


def fmt(v) -> str:
    return "—" if v is None else (f"{v:g}" if isinstance(v, (int, float)) else str(v))


def main() -> int:
    ref_name, new_name = sys.argv[1:3]
    ref, new = load(ref_name), load(new_name)
    ref_by = {s["scenario"]: s for s in ref["scenarios"]}
    print(f"# Mesures {ref_name} (avant) et {new_name} (après)\n")
    for label, d in (("avant", ref), ("après", new)):
        m = d["meta"]
        print(f"* **{label}** — configuration `{m['configuration']}`, {m['date_utc']}, {m['iterations']} passes mesurées après {m['warmups']} d'échauffement ; images : "
              + " ; ".join(f"{k} `{v}`" for k, v in m["images"].items()))
    print(f"* Volumes après chaque mesure (identiques : même cliché, mêmes écritures) : avant {ref['meta']['volumes']} — après {new['meta']['volumes']}\n")
    print("## 1. Instructions SQL, transactions, verrous, répétitions (médiane de 5 passes ; « tx » = transactions explicites BEGIN…COMMIT)\n")
    print("| Parcours | SQL avant | SQL après | tx avant | tx après | durée SQL cumulée avant → après (ms) | transaction la plus longue avant → après (ms) | verrou conservé avant → après (ms) | instruction répétée avant → après |")
    print("|---|---|---|---|---|---|---|---|---|")
    for s in new["scenarios"]:
        r = ref_by.get(s["scenario"])
        if "error" in s or not r or "error" in r:
            print(f"| {s['scenario']} | {'ERREUR' if r is None or 'error' in r else r['sql_count']} | {'ERREUR' if 'error' in s else s['sql_count']} | | | | | | |")
            continue
        print(f"| {s['scenario']} | {fmt(r['sql_count'])} | {fmt(s['sql_count'])} | {fmt(r['transactions'])} | {fmt(s['transactions'])} | {fmt(r['sql_ms'])} → {fmt(s['sql_ms'])} | "
              f"{fmt(r['max_tx_ms'])} → {fmt(s['max_tx_ms'])} | {fmt(r['max_lock_hold_ms'])} → {fmt(s['max_lock_hold_ms'])} | {r['max_repeat']} → {s['max_repeat']} |")
    print("\n## 2. Durée HTTP médiane (indicative : poste partagé, 5 passes ; dispersion = min–max des passes non conservée, voir les JSON)\n")
    print("| Parcours | HTTP avant (ms) | HTTP après (ms) |\n|---|---|---|")
    for s in new["scenarios"]:
        r = ref_by.get(s["scenario"])
        if "error" in s or not r or "error" in r:
            continue
        print(f"| {s['scenario']} | {fmt(r['http_ms_median'])} | {fmt(s['http_ms_median'])} |")
    print("\n## 3. Plans EXPLAIN (ANALYZE, BUFFERS) des lectures critiques (jusqu'à 6 requêtes par parcours, les plus lentes d'abord ; « avant » = SQL écrit à la main, « après » = SQL de Hibernate)\n")
    print("| Parcours | côté | requête (début) | exécution (ms) | Seq Scan |\n|---|---|---|---|---|")
    for s in new["scenarios"]:
        r = ref_by.get(s["scenario"])
        for label, sc in (("avant", r), ("après", s)):
            for p in (sc or {}).get("plans", []):
                q = " ".join(p["sql"].split())[:80].replace("|", "/")
                print(f"| {s['scenario'][:46]} | {label} | `{q}` | {fmt(p['execution_ms'])} | {', '.join(p['seq_scans'][:3])}{'…' if len(p['seq_scans']) > 3 else ''} |")
    lock_ref, lock_new = OUT / "lock-reference-jdbcclient.json", OUT / "lock-jpa-4416498.json"
    if lock_ref.exists() and lock_new.exists():
        la = {x["scenario"]: x for x in json.loads(lock_ref.read_text(encoding="utf-8"))["scenarios"]}
        lb = {x["scenario"]: x for x in json.loads(lock_new.read_text(encoding="utf-8"))["scenarios"]}
        print("\n## 4. Transactions et verrous en régime établi (15 passes d'échauffement non comptées, puis 40 passes ; médiane / 90ᵉ centile / maximum, en ms)\n")
        print("| Parcours | transaction la plus longue avant | après | verrou conservé avant | après | instructions avant → après |\n|---|---|---|---|---|---|")

        def f(v):
            v = sorted(v)
            return f"{v[len(v) // 2]:.0f} / {v[min(len(v) - 1, int(.9 * len(v)))]:.0f} / {v[-1]:.0f}"
        for k, x in la.items():
            y = lb.get(k)
            if not y or "tx_ms_per_pass" not in x or "tx_ms_per_pass" not in y:
                continue
            print(f"| {k} | {f(x['tx_ms_per_pass'])} | {f(y['tx_ms_per_pass'])} | {f(x['lock_hold_ms_per_pass'])} | {f(y['lock_hold_ms_per_pass'])} | {fmt(x['sql_count'])} → {fmt(y['sql_count'])} |")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
