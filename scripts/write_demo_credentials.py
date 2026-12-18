#!/usr/bin/env python3
"""Écrit IDENTIFIANTS-DEMO.local.md à la racine : adresses directes et identifiants de chaque rôle, à copier-coller dans les champs de connexion.

Les mots de passe sont lus dans .env et écrits dans CE SEUL fichier, qui est IGNORÉ par git (`*.local.md`) : il ne doit jamais être commité, collé dans un message ni publié. Rien n'est affiché
dans le terminal. À relancer après un changement de .env.

    .venv/Scripts/python scripts/write_demo_credentials.py
"""
from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "Backend" / "data" / "database"))
from common import env  # noqa: E402

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")

ACCOUNTS = [
    ("Client (boutique)", "customer.a", "http://localhost:8081", "commander, suivre sa commande et son livreur sur la carte, profil"),
    ("Client (boutique), second compte", "customer.b", "http://localhost:8081", "idem, autre client"),
    ("Administrateur", "admin.demo", "http://localhost:8082", "tout le back-office, rapports de chiffre d'affaires, relance des rapports"),
    ("Analyste", "analyst.demo", "http://localhost:8082", "lecture, tableaux de bord, chiffre d'affaires hebdomadaire et mensuel"),
    ("Logistique", "logistics.demo", "http://localhost:8082", "stock, commandes, affectation des livraisons"),
    ("Commercial", "sales.demo", "http://localhost:8082", "commandes, réparations, plan d'achats"),
    ("Responsable catalogue", "catalog.demo", "http://localhost:8082", "produits et photos"),
    ("Livreur", "courier.a", "http://localhost:8082/courier", "ses livraisons, partage de position, trajet de démonstration"),
    ("Livreur, second compte", "courier.b", "http://localhost:8082/courier", "idem, autre livreur"),
]


def main() -> int:
    seed = env("SEED_USER_PASSWORD")
    kc_user, kc_pw = __import__("os").environ.get("KEYCLOAK_ADMIN_USER", "kc_admin"), env("KEYCLOAK_ADMIN_PASSWORD")
    gf_user, gf_pw = __import__("os").environ.get("GRAFANA_ADMIN_USER", "grafana_admin"), env("GRAFANA_ADMIN_PASSWORD")
    mn_user, mn_pw = __import__("os").environ.get("MINIO_ROOT_USER", "minio_root"), env("MINIO_ROOT_PASSWORD")
    rows = "\n".join(f"| {role} | `{user}` | `{seed}` | {url} | {what} |" for role, user, url, what in ACCOUNTS)
    text = f"""# Identifiants de démonstration (LOCAL, ne pas partager, ne pas versionner)

Ce fichier est ignoré par git. Il sert à **copier-coller** les identifiants dans les champs de connexion : aucun compte à recréer. Régénéré par `python scripts/write_demo_credentials.py`.

## Adresses à ouvrir pour la démonstration
| Outil | Adresse | Connexion |
|---|---|---|
| **Boutique client** | http://localhost:8081 | compte client ci-dessous |
| **Back-office** | http://localhost:8082 | compte du rôle ci-dessous |
| **Grafana** (tableaux de bord) | http://localhost:13000 | `{gf_user}` / `{gf_pw}` |
| **Prometheus** (métriques) | http://localhost:19090 | aucune |
| **Keycloak** (comptes, rôles, clients) | http://localhost:18080/admin (realm `reloop`) | `{kc_user}` / `{kc_pw}` |
| **Mailpit** (e-mails envoyés aux clients) | http://127.0.0.1:18025 | aucune |
| **Airflow** (rapports planifiés) | http://127.0.0.1:18085 | aucune |
| Flink (alertes de stock) | http://127.0.0.1:18082 | aucune |
| MinIO (stockage du lac) | http://localhost:19001 | `{mn_user}` / `{mn_pw}` |
| API (passerelle) | http://localhost:18081 | jeton (401 sans connexion : normal) |

## Comptes par rôle (même mot de passe pour tous les comptes de démonstration)
| Rôle | Identifiant | Mot de passe | Adresse | Ce que le compte peut faire |
|---|---|---|---|---|
{rows}

Un visiteur sans compte peut consulter le catalogue et les fiches publiées sur http://localhost:8081 ; « Créer un compte » crée un client particulier (page d'inscription Keycloak).

## Rappels
- Les e-mails de commande confirmée et de colis pris en charge arrivent dans **Mailpit** (pas dans une vraie boîte) tant que `scripts/configure_real_email.ps1 -Enable` n'a pas été lancé.
- **Quoi montrer, rôle par rôle, où sont les rapports batch et les alertes** : `docs/guide-demo.md`.
- **Scénarios de démonstration par rôle** : `docs/scenarios-demo.md` ; **questions à coller dans l'assistant** : `QUESTIONS-ASSISTANT-DEMO.txt` (racine).
- **Grafana** : écran de connexion, coller l'identifiant et le mot de passe de la ligne Grafana ci-dessus ; **Prometheus**, Airflow, Flink, Mailpit : aucune connexion. **Keycloak** : coller `kc_admin` et son mot de passe, puis choisir le royaume `reloop` en haut à gauche.
- **Stripe** : le paiement est simulé, il n'y a pas encore de tableau de bord Stripe (voir `docs/guide-demo.md`, section 6).
- Vérifier que tout est up : `python scripts/health_check.py`. Tester les assistants : `.venv/Scripts/python scripts/assistant_smoke.py`.
"""
    out = ROOT / "IDENTIFIANTS-DEMO.local.md"
    out.write_text(text, encoding="utf-8")
    print(f"écrit : {out.name} (contient des mots de passe locaux : ignoré par git, ne pas partager)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
