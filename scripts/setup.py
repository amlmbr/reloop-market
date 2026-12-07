#!/usr/bin/env python3
"""Génère / complète le fichier .env local avec des secrets aléatoires (jamais committé).

Usage :
    python scripts/setup.py            # crée .env, ou AJOUTE les variables manquantes sans toucher aux existantes
    python scripts/setup.py --force    # régénère tous les secrets (les volumes existants gardent
                                       # leurs anciens mots de passe : voir docs/runbooks/databases.md)

Les valeurs non secrètes (ports, noms d'utilisateur, URLs) sont reprises de .env.example.
Aucun secret n'est affiché.
"""
from __future__ import annotations

import argparse
import secrets
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
EXAMPLE = ROOT / ".env.example"
TARGET = ROOT / ".env"


def parse_example() -> list[tuple[str, str | None, str]]:
    """Retourne (clé, valeur, ligne brute) ; valeur None pour commentaire/vide."""
    out = []
    for line in EXAMPLE.read_text(encoding="utf-8").splitlines():
        if not line.strip() or line.lstrip().startswith("#") or "=" not in line:
            out.append(("", None, line))
        else:
            key, _, value = line.partition("=")
            out.append((key.strip(), value.strip(), line))
    return out


def read_env(path: Path) -> dict[str, str]:
    values: dict[str, str] = {}
    if path.exists():
        for line in path.read_text(encoding="utf-8").splitlines():
            if "=" in line and not line.lstrip().startswith("#"):
                k, _, v = line.partition("=")
                values[k.strip()] = v.strip()
    return values


def new_secret() -> str:
    # urlsafe : pas de caractères à échapper dans .env, JDBC, URI Mongo ou psql
    return secrets.token_urlsafe(24)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--force", action="store_true", help="régénère tous les secrets")
    args = ap.parse_args()

    existing = read_env(TARGET)
    keep_existing = bool(existing) and not args.force

    lines: list[str] = []
    generated = added = 0
    missing_any = False
    for key, value, raw in parse_example():
        if value is None:
            lines.append(raw)
            continue
        if key not in existing:
            missing_any = True
        if keep_existing and existing.get(key):
            lines.append(f"{key}={existing[key]}")
        elif value == "":
            lines.append(f"{key}={new_secret()}")
            generated += 1
            added += 0 if args.force or not existing else 1
        else:
            lines.append(f"{key}={existing.get(key, value) if not args.force or key in existing else value}")
    if keep_existing and generated == 0 and not missing_any:
        print(f"{TARGET.name} est complet : rien à faire (utilisez --force pour régénérer les secrets).")
        return 0
    TARGET.write_text("\n".join(lines) + "\n", encoding="utf-8")
    try:
        TARGET.chmod(0o600)
    except OSError:
        pass  # Windows : droits gérés par l'ACL du dossier utilisateur
    print(f"{TARGET.name} écrit : {generated} secrets générés localement ({added} ajoutés à un fichier existant ; non affichés, non versionnés).")
    return 0


if __name__ == "__main__":
    sys.exit(main())
