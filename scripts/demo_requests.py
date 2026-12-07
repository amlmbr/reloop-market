#!/usr/bin/env python3
"""Prépare la démonstration « aide à la décision » : crée quelques demandes de réparation RÉELLES (via l'API et la passerelle, compte commercial)
sur des modèles d'équipement du catalogue, pour que le plan d'achats et la prévision aient des dossiers à traiter.

    python scripts/demo_requests.py            # crée jusqu'à 6 demandes (relançable : une clé d'idempotence stable par demande, aucun doublon)
    python scripts/demo_requests.py --count 3

Les demandes sont créées au nom du compte commercial `sales.demo` (le libellé du demandeur vient du jeton). Aucune pièce n'est réservée : la correspondance ne réserve jamais sans l'accord de l'utilisateur.
Prérequis : pile `core` démarrée (python scripts/up.py), compte `sales.demo` (mot de passe = SEED_USER_PASSWORD du .env, jamais affiché).
"""
from __future__ import annotations

import argparse
import hashlib
import sys
from pathlib import Path

import httpx

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tests" / "integration" / "auth"))
import kc  # noqa: E402  (aide de test : connexion Keycloak réelle)

GATEWAY = "http://127.0.0.1:18081"
SYMPTOMS = {"PUMP": "Fuite au niveau de la pompe, pression insuffisante", "ELECTRONIC_BOARD": "La carte ne démarre plus", "MOTOR": "Le moteur chauffe et s'arrête",
            "SENSOR": "Température affichée incohérente", "ACCESSORY": "Joint usé"}


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--count", type=int, default=6)
    n = ap.parse_args().count
    token = kc.login("reloop-admin-web", "sales.demo", kc.seed_password()).access_token
    h = {"Authorization": f"Bearer {token}"}
    models = httpx.get(f"{GATEWAY}/v1/repairs/equipment-models", headers=h, timeout=30)
    models.raise_for_status()
    todo = [m["model"] for m in models.json() if m.get("products", 0) > 0][:n]
    if not todo:
        raise SystemExit("aucun modèle d'équipement dans le catalogue")
    created = 0
    for i, model in enumerate(todo):
        category = list(SYMPTOMS)[i % 4]
        key = "demo-" + hashlib.sha1(f"{model}|{category}".encode()).hexdigest()[:20]          # stable : relancer ne duplique pas
        r = httpx.post(f"{GATEWAY}/v1/repairs", headers={**h, "Idempotency-Key": key}, timeout=60,
                       json={"equipment_model": model, "category": category, "symptom": SYMPTOMS[category]})
        if r.status_code in (200, 201):
            created += r.status_code == 201
            print(f"  {model:<28} {category:<18} -> {r.json()['status']}")
        else:
            print(f"  {model:<28} refusée ({r.status_code}) : {r.text[:120]}")
    print(f"{created} demande(s) créée(s) ; ouvrez le back-office > Approvisionnements pour le plan d'achats et la prévision.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
