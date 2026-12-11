# airflow : orchestration, contrôles et rapport hebdomadaire

**Rôle** : Apache Airflow 2.10 (mode local, `LocalExecutor`) qui planifie les contrôles de la plateforme de données et produit le **rapport hebdomadaire du chiffre d'affaires**. Profil Compose `orchestration`.

| | |
|---|---|
| Accès | http://127.0.0.1:18085 (sans authentification, **ce PC seulement**, jamais exposé) |
| Mémoire | environ 1,4 Go |
| Mesures | StatsD d'Airflow converti pour Prometheus par `statsd-exporter` (ADR-037) |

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

## Voir aussi
ADR-029 (orchestration), ADR-035 (rapport hebdomadaire), `docs/runbooks/rapport-hebdomadaire.md`.
