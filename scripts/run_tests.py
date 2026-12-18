#!/usr/bin/env python3
"""Lance les tests PAR NIVEAU (pyramide de tests, voir tests/README.md) et affiche un tableau de synthèse.

    python scripts/run_tests.py                       # niveaux rapides : static, unit, contract (aucun conteneur requis, ~1 min)
    python scripts/run_tests.py --level integration   # services et bases RÉELS (python scripts/up.py d'abord)
    python scripts/run_tests.py --level static,unit,contract,integration
    python scripts/run_tests.py --level all           # + data (Kafka/Spark, lent) + e2e (navigateur)
    python scripts/run_tests.py --level unit --evidence   # écrit docs/evidence/tests-<niveaux>-<date>.txt

Niveaux : static (secrets, en-têtes, types) · unit (fonctions pures, sans réseau) · java (JUnit, Maven dans Docker) · contract (OpenAPI/GraphQL/événements) · integration (db, auth, services, repairs)
          · data (pipeline temps réel) · e2e (Playwright sur les applications exportées).
Code de sortie : 0 si tout passe, 1 sinon, 3 si une autre exécution de test détient déjà la pile. Un niveau en échec n'empêche pas les suivants de s'exécuter (le tableau final dit tout).

ISOLATION (tests/run_guard.py). Les niveaux integration, data et e2e partagent UNE pile réelle : le lanceur prend un VERROU EXCLUSIF pour toute la durée de l'exécution
(une seconde exécution est refusée avec le nom du détenteur) et exécute les niveaux SÉQUENTIELLEMENT, dans l'ordre ci-dessus. L'identité de l'exécution est transmise
aux sous-processus (pytest, Playwright, helper.py) : chacun nomme ses produits `RL-TST-<identité>-…` et ne purge que ce qui lui appartient.
"""
from __future__ import annotations

import argparse
import os
import re
import shutil
import subprocess
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tests"))
import run_guard  # noqa: E402  (verrou d'exécution et identité des données de test)

SHARED_STACK = {"integration", "data", "e2e"}      # niveaux qui lisent et écrivent la pile réelle : exécution exclusive
PY = str(ROOT / ".venv" / ("Scripts/python.exe" if os.name == "nt" else "bin/python"))
NPM = (shutil.which("npm.cmd") or shutil.which("npm")) if os.name == "nt" else (shutil.which("npm") or "npm")
if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")

# niveau -> liste d'étapes (nom, commande, dossier de travail)
LEVELS: dict[str, list[tuple[str, list[str], Path]]] = {
    "static": [
        ("secrets", [sys.executable, "scripts/secret_scan.py"], ROOT),
        ("en-têtes de code", [sys.executable, "scripts/check_headers.py"], ROOT),
        ("types TypeScript", [NPM, "run", "typecheck"], ROOT),
    ],
    "unit": [
        ("catalog-service", [PY, "-m", "pytest", "-q"], ROOT / "Backend" / "services" / "catalog-service"),
        ("insights-service", [PY, "-m", "pytest", "-q"], ROOT / "Backend" / "services" / "insights-service"),
        ("auth-service (façade Keycloak)", [PY, "-m", "pytest", "-q"], ROOT / "Backend" / "services" / "auth-service"),
        ("gateway-auth-service (validateur JWT de la gateway NGINX)", [PY, "-m", "pytest", "-q"], ROOT / "Backend" / "services" / "gateway-auth-service"),
        ("repairs-service (+ recommandations A4/A5/A8)", [PY, "-m", "pytest", "-q"], ROOT / "Backend" / "services" / "repairs-service"),
        ("pipeline de données : pseudonymisation (sans Spark)", [PY, "-m", "pytest", "tests", "-q", "-p", "no:cacheprovider"], ROOT / "Backend" / "data" / "streaming"),
        ("Airflow : contrôles du pipeline et rapport hebdomadaire (périodes, définitions, exports relus)", [PY, "-m", "pytest", "tests", "-q", "-p", "no:cacheprovider"], ROOT / "Backend" / "data" / "airflow"),
        ("assistant-service (A6/A9, sans modèle ni réseau)", [PY, "-m", "pytest", "tests/unit", "-q"], ROOT / "Backend" / "services" / "assistant-service"),
        ("JavaScript (tokens, client API, back-office, formulaire client)", [NPM, "test", "-w", "@reloop/design-tokens", "-w", "@reloop/api-client", "-w", "@reloop/admin", "-w", "@reloop/customer"], ROOT),
    ],
    "java": [("JUnit des services Java (Maven dans Docker)", [sys.executable, "scripts/maven_test.py"], ROOT)],
    "contract": [("OpenAPI / événements", [PY, "-m", "pytest", "tests", "-q", "-m", "contract"], ROOT)],
    "integration": [("db, auth, services, repairs, assistant", [PY, "-m", "pytest", "tests", "-q", "-m", "integration and not data"], ROOT)],
    "data": [("Kafka, Spark, Delta, insights, observabilité", [PY, "-m", "pytest", "tests", "-q", "-m", "data"], ROOT)],
    "e2e": [("navigateur (Playwright)", [NPM, "run", "test", "-w", "@reloop/e2e"], ROOT)],
}
DEFAULT = ["static", "unit", "contract"]


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--level", default=",".join(DEFAULT), help="niveaux séparés par des virgules, ou « all »")
    ap.add_argument("--evidence", action="store_true", help="écrit la sortie dans docs/evidence/")
    a = ap.parse_args()
    levels = list(LEVELS) if a.level == "all" else [x.strip() for x in a.level.split(",") if x.strip()]
    unknown = [x for x in levels if x not in LEVELS]
    if unknown:
        raise SystemExit(f"niveau inconnu : {unknown} ; valeurs : {', '.join(LEVELS)}")

    run = None
    if SHARED_STACK & set(levels):
        try:
            run = run_guard.acquire("run_tests " + ",".join(levels))
        except run_guard.RunLocked as e:
            print(f"REFUSÉ : {e}", file=sys.stderr)
            return run_guard.EXIT_LOCKED
        print(f"exécution {run.run_id} : verrou exclusif pris (données de test marquées RL-TST-{run.run_id}-*)", flush=True)
    try:
        return _run(levels, a)
    finally:
        if run:
            run_guard.release(run)


def mask_tokens(text: str) -> str:
    """Une preuve est versionnée : pytest y recopie parfois un jeton d'essai (même tronqué) dans le détail d'un échec."""
    return re.sub(r"eyJ[A-Za-z0-9_.\-]{16,}", "<jeton masqué>", text)


def _run(levels: list[str], a) -> int:
    rows, log = [], []
    for lv in levels:
        for name, cmd, cwd in LEVELS[lv]:
            print(f"\n=== [{lv}] {name}", flush=True)
            t0 = time.time()
            r = subprocess.run(cmd, cwd=cwd, capture_output=True, text=True, encoding="utf-8", errors="replace")
            out = (r.stdout or "") + (r.stderr or "")
            print("\n".join(out.strip().splitlines()[-6:]))
            rows.append((lv, name, "OK" if r.returncode == 0 else "ÉCHEC", time.time() - t0))
            log.append(f"=== [{lv}] {name} — code {r.returncode}\n{out[-4000:]}")
    print("\n  Niveau        Étape                                         Résultat   Durée")
    for lv, name, res, d in rows:
        print(f"  {lv:<13} {name:<45} {res:<9} {d:6.1f} s")
    failed = [r for r in rows if r[2] != "OK"]
    print(f"\n  {len(rows) - len(failed)}/{len(rows)} étapes réussies" + (" — ÉCHEC" if failed else " — tout est vert"))
    if a.evidence:
        out = ROOT / "docs" / "evidence" / f"tests-{'+'.join(levels)}-{datetime.now(timezone.utc):%Y%m%dT%H%M%SZ}.txt"
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(mask_tokens("\n\n".join(log)), encoding="utf-8")
        print(f"  preuve : {out.relative_to(ROOT).as_posix()}")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
