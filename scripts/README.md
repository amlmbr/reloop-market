# scripts/ : outils en ligne de commande (Python)

| Script | Usage |
|---|---|
| `up.py` | **UNE commande pour tout démarrer** : `.env`, venv, Docker Compose, données de démonstration ; `--data`, `--all`, `--apps`, `--down` |
| `setup.py` | génère `.env` avec des secrets aléatoires (jamais versionné) |
| `run_tests.py` | lance les tests par niveau (static, unit, contract, integration, data, e2e) et affiche un tableau |
| `secret_scan.py`, `check_headers.py` | garde-fous : aucun secret dans le dépôt ; chaque fichier source dit son rôle |
| `demo_access.py` | démonstration des droits devant le jury : sans jeton 401, mauvais rôle 403, bon rôle 200 (vrais jetons Keycloak) |
| `demo_requests.py` | crée des demandes de réparation de démonstration (plan d'achats, prévision) |
| `retrain_recommendations.py` | réentraîne le modèle sur le catalogue et les commandes actuels, puis le met en service |
| `publish_offers.py` | publie les remises « acheté avec » choisies par le modèle (`--clear` pour les retirer) |
| `build_demo_images.py` | construit les images Docker de démonstration (PostgreSQL + MongoDB remplis) |
| `load_local_databases.py` | crée une nouvelle base `reloop_market` dans VOS bases locales |
| `backup_restore_check.py`, `explain_demo.py` | sauvegarde + restauration isolée ; plans EXPLAIN avant/après index |
| `gen_data_dictionary.py` | régénère `docs/architecture/data-dictionary.md` |
| `keycloak_reimport.py`, `reset_data_platform.py`, `reset_dev.py` | opérations de développement (destructives : confirmation obligatoire) |

## Vue d'ensemble
| Pour… | Commande (PowerShell) |
|---|---|
| **Lancer toute la démonstration** (Docker, application, vérifications, données simulées, livraison en direct, pages ouvertes) | `.\scripts\demo.ps1` |
| **Provoquer / réparer une panne** (paiement, commandes, Spark, Airflow, Flink, Kafka…) | `.\scripts\panne.ps1 -Liste` · `.\scripts\panne.ps1 spark arreter` · `.\scripts\panne.ps1 spark demarrer` |
| Données simulées (commandes, livraisons, réparations avec réparateurs) et **livraison en direct** | `.venv\Scripts\python scripts\demo_donnees.py donnees` · `... livraison --minutes 8` |
| Historique simulé de 5 semaines (courbes du tableau de bord) | `.venv\Scripts\python scripts\demo_historique.py` |
| Vérifier que tout répond | `.venv\Scripts\python scripts\health_check.py` |
| Tester les assistants | `.venv\Scripts\python scripts\assistant_smoke.py` |
| Sauvegarde et restauration isolée du lac | `.venv\Scripts\python scripts\lake_backup_restore.py` |

