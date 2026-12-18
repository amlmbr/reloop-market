# airflow : orchestration, contrôles et rapport hebdomadaire

**Rôle** : Apache Airflow 2.10 (mode local, `LocalExecutor`) qui planifie les contrôles de la plateforme de données et produit le **rapport hebdomadaire du chiffre d'affaires**. Profil Compose `orchestration`.

| | |
|---|---|
| Accès | http://127.0.0.1:18085 (sans authentification, **ce PC seulement**, jamais exposé) |
| Mémoire | environ 1,4 Go |
| Mesures | StatsD d'Airflow converti pour Prometheus par `statsd-exporter` (ADR-037) |

## Vue d'ensemble
```mermaid
flowchart LR
    A[Airflow\nlundi 08:00 Paris] -->|planifie| B[Spark batch]
    B -->|lit une version figée de curated| C[(MinIO / Delta)]
    B --> D[PostgreSQL analytics\nrapport + fichiers PDF/XLSX/CSV]
    B --> E[Tables Delta weekly_revenue]
    D --> F[Back-office : Rapports]
    D --> G[E-mail aux destinataires]
    A -->|verdict| H{Rapport valide ?}
    H -->|non| I[Exécution en ÉCHEC]
```
**Pourquoi Airflow** : les rapports exigent de la **planification**, des **dépendances**, des **reprises** et surtout un **verdict explicite** : une tâche finale fait échouer l'exécution si le rapport est invalidé (un rapport faux n'est jamais « réussi »). Quatre DAG : rapport hebdomadaire, relève des demandes de relance (chaque minute, avec bail), surveillance du flux (toutes les 5 min), contrôle du contrat des événements (toutes les 15 min).

## DAG (`dags/`)
| DAG | Rôle |
|---|---|
| `event_contract_check` | vérifie que les événements reçus respectent le contrat |
| `pipeline_monitor` | surveille l'état du pipeline (retard, signe de vie) |
| `reloop_checks` | vérifications ReLoop de la plateforme |
| `reloop_weekly_revenue_report` | **lundi 08:00 Europe/Paris**, semaine civile terminée : résoudre la période → calcul Spark → contrôles → exports PDF, CSV, XLSX **relus** → notification → clôture de la demande (ADR-035) |
| `reloop_weekly_revenue_requests` | relève les demandes de relance faites depuis le back-office |

Le paquet `dags/reloop_reporting/` contient la logique du rapport : `periods` (semaine civile et changements d'heure), `definitions` (définitions financières, rattachement paiement/commande durable), `weekly_revenue_job` (job Spark), `exports`, `store`, `notify`.

## Règles importantes
- Une relance de la même semaine ne crée **aucun doublon** ; si les chiffres sont identiques, rien n'est publié ni envoyé ; s'ils diffèrent, une **révision** numérotée est créée et notifiée.
- La décision d'envoyer un e-mail vient de l'état en base, jamais d'une valeur passée entre tâches.
- Lancer un DAG : `airflow dags trigger …`, **jamais** `airflow dags test` pendant que l'ordonnanceur tourne (deux calculs en parallèle).

## Lancer et tester
```bash
docker compose --profile core --profile data --profile orchestration up -d airflow-scheduler airflow-webserver
cd Backend/data/airflow && ../../../.venv/Scripts/python -m pytest tests -q          # tests unitaires (périodes, définitions, exports, contrôles)
.venv/Scripts/python -m pytest tests/integration/data/test_weekly_report.py -q -p no:cacheprovider   # chaîne réelle
```

## Fiabilité (audit, 2026-12-18)
- **Verdict du DagRun** : `weekly_revenue_report` se termine par une tâche `verdict` (`all_done`) qui **fait échouer le DagRun** si le calcul, le contrôle, l'export ou la notification a échoué, même si la clôture de la demande (`close_request`) a réussi.
- **Demandes de relance** : bail de 3 minutes ; `reconcile` remet en attente une demande abandonnée avant le déclenchement, ou la rattache au DagRun déjà créé (`request__<id>`).
- **Publication** : état par cible (`weekly_report_publications`), écritures Delta par `MERGE` (clés stables) ; une relance `UNCHANGED` répare une cible oubliée.
- **E-mails** : `SENDING` avant l'envoi, `Message-ID` stable, renvoi signalé `[doublon possible]` après une issue inconnue. Mailpit reste la capture.
- Définition du rapport et rapprochement avec l'assistant : `docs/architecture/flux-et-rapports.md`.

## Voir aussi
ADR-029 (orchestration), ADR-035 (rapport hebdomadaire), `docs/runbooks/rapport-hebdomadaire.md`.
