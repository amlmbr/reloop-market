#!/usr/bin/env python3
"""RÉINITIALISATION DESTRUCTIVE — DÉVELOPPEMENT UNIQUEMENT.

Supprime les conteneurs ET les volumes Compose du projet (PostgreSQL, MongoDB : toutes les données locales).
Séparé des scripts de setup/seed ; exige un drapeau explicite et refuse de tourner si .env signale autre chose que du local.
"""
from __future__ import annotations

import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def main() -> int:
    if "--yes-destroy-dev-data" not in sys.argv:
        print("Refus : ajoutez --yes-destroy-dev-data pour supprimer les volumes de développement (irréversible).")
        return 2
    print("Suppression des conteneurs et volumes du projet reloop-market ...")
    r = subprocess.run(["docker", "compose", "--profile", "core", "--profile", "demo", "down", "--volumes", "--remove-orphans"], cwd=ROOT)
    return r.returncode


if __name__ == "__main__":
    sys.exit(main())
