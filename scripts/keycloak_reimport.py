#!/usr/bin/env python3
"""Supprime le realm `reloop` puis redémarre Keycloak pour ré-importer Backend/infrastructure/keycloak/realm/reloop-realm.json.

DÉVELOPPEMENT UNIQUEMENT : les utilisateurs inscrits localement dans ce realm sont perdus.
    .venv/Scripts/python scripts/keycloak_reimport.py --yes
"""
from __future__ import annotations

import json
import subprocess
import sys
import urllib.parse
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "Backend" / "data" / "database"))
from common import env  # noqa: E402

BASE = f"http://127.0.0.1:{__import__('os').environ.get('KEYCLOAK_PORT', '18080')}"


def main() -> int:
    if "--yes" not in sys.argv:
        print("Refus : ajoutez --yes (le realm local sera supprimé puis ré-importé).")
        return 2
    body = urllib.parse.urlencode({"grant_type": "password", "client_id": "admin-cli",
                                   "username": env("KEYCLOAK_ADMIN_USER"), "password": env("KEYCLOAK_ADMIN_PASSWORD")}).encode()
    tok = json.load(urllib.request.urlopen(urllib.request.Request(f"{BASE}/realms/master/protocol/openid-connect/token", data=body)))["access_token"]
    req = urllib.request.Request(f"{BASE}/admin/realms/reloop", method="DELETE", headers={"Authorization": f"Bearer {tok}"})
    try:
        urllib.request.urlopen(req)
        print("realm reloop supprimé")
    except urllib.error.HTTPError as e:
        if e.code != 404:
            raise
        print("realm absent (rien à supprimer)")
    return subprocess.run(["docker", "compose", "--profile", "core", "restart", "keycloak"], cwd=ROOT).returncode


if __name__ == "__main__":
    sys.exit(main())
