#!/usr/bin/env python3
"""Contrôle exécuté à CHAQUE COMMIT (hook ci/hooks/pre-commit) ; le commit est refusé si une étape échoue.

    python ci/run.py                 # secrets, types, tests unitaires et de contrat (aucun conteneur)
    python ci/run.py --staged        # idem + ce que les fichiers du commit exigent : JUnit (Java ou .proto), nginx -t (passerelle)
    python ci/run.py --full          # idem + JUnit, intégration et navigateur (pile démarrée : scripts/up.py), long

Le pipeline équivalent côté serveur est .github/workflows/ci.yml : il ne tournera que le jour où un dépôt distant existe.
"""
from __future__ import annotations

import argparse
import hashlib
import os
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
TYPES = ROOT / "Frontend" / "packages" / "shared-types" / "src"
NPM = shutil.which("npm.cmd") or shutil.which("npm") or "npm"
if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")


def step(label: str, command: list[str]) -> bool:
    print(f"\n### ci : {label}", flush=True)
    # git exporte GIT_DIR/GIT_INDEX_FILE vers les hooks : les tests qui lancent git ou docker ne doivent pas en hériter
    env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
    return subprocess.run(command, cwd=ROOT, env=env).returncode == 0


def staged_files() -> list[str]:
    out = subprocess.run(["git", "diff", "--cached", "--name-only", "--diff-filter=ACMRD"], cwd=ROOT, capture_output=True, text=True, check=True)
    return out.stdout.splitlines()


def types_digest() -> str:
    h = hashlib.sha256()
    for p in sorted(TYPES.rglob("*")):
        if p.is_file():
            h.update(p.read_bytes().replace(b"\r\n", b"\n"))
    return h.hexdigest()


def types_are_current() -> bool:
    before = types_digest()
    if not step("types TypeScript régénérés depuis l'OpenAPI", [NPM, "run", "gen:types", "--silent"]):
        return False
    if types_digest() != before:
        print("ci : les types générés n'étaient pas à jour ; ils viennent d'être régénérés, ajoutez-les au commit.")
        return False
    return True


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--staged", action="store_true", help="adapte les étapes aux fichiers ajoutés au commit")
    ap.add_argument("--full", action="store_true", help="ajoute JUnit, intégration et navigateur")
    a = ap.parse_args()
    changed = staged_files() if a.staged else []
    java = a.full or any(f.endswith((".java", ".proto", "pom.xml")) for f in changed)
    gateway = a.full or any(f.startswith("Backend/gateway/") for f in changed)
    levels = ["static", "unit", "contract"] + (["java"] if java else []) + (["integration", "e2e"] if a.full else [])

    ok = types_are_current()
    ok = step(f"niveaux {', '.join(levels)}", [sys.executable, "scripts/run_tests.py", "--level", ",".join(levels)]) and ok
    if gateway:
        ok = step("image de la passerelle", ["docker", "build", "-q", "-t", "reloop-gateway-ci", "Backend/gateway"]) and ok
        ok = step("nginx -t", ["docker", "run", "--rm", "reloop-gateway-ci", "nginx", "-t"]) and ok
    print(f"\n### ci : {'tout est vert' if ok else 'ÉCHEC — commit refusé'}")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
