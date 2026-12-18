# insights-service : tableaux de bord, centre d'alertes, notifications et rapport hebdomadaire

**Rôle** : expose les données analytiques (alimentées par Spark et Flink) et porte le **centre d'alertes** : incidents, traitement par les équipes, abonnements, e-mails, et le rapport hebdomadaire du chiffre d'affaires.

| | |
|---|---|
| Technologie | Python, FastAPI ; un second processus, le **worker de notifications** (`python -m app.worker`) |
| Port | `8005` (API) ; `9110` (mesures du worker, réseau Compose seulement) |
| Données | PostgreSQL, schéma `analytics`, migrations Alembic `alembic/sql/V1` à `V8` (SQL repris tel quel de la forme Flyway) |
| Dépend de | PostgreSQL, Keycloak ; Mailpit (e-mails captés) ; Spark/Flink écrivent dans ses tables |

## Vue d'ensemble
| | |
|---|---|
| **Technologie** | Python 3.12 · FastAPI · psycopg · **Alembic** (migrations SQL versionnées) · worker de notifications (même image) |
| **Port · données** | 8005 · PostgreSQL, schéma `analytics` (alimenté par Spark, Flink et Airflow) |
| **Protocoles** | REST (lecture des indicateurs, alertes, rapports) ; ne publie rien dans Kafka |

### Pourquoi ce choix
Le back-office a besoin de **vues déjà calculées** (commandes par minute, ventes, alertes) sans interroger les services transactionnels : `insights-service` expose le schéma `analytics` en **lecture** et porte le **centre d'alertes**. Les migrations sont des fichiers SQL versionnés (Alembic) rejouables sur une base neuve ou existante.

### Méthode
- **Alertes métier** (stock bas, saturation d'entrepôt, pic de commandes, paiements refusés, panier abandonné) : un **moteur propriétaire** par règle (Spark ou Flink), incidents avec cycle de vie (ouvert, répété, résolu), traitement par l'équipe (acquitter, affecter, commenter, différer), abonnements et e-mails par un **worker** idempotent.
- **Rapports du chiffre d'affaires** : hebdomadaire (révisions numérotées, comparaison, qualité des données, exports PDF / XLSX / CSV, relance d'une semaine terminée) et **mensuel** (somme des jours des rapports hebdomadaires courants, couverture indiquée).
- **Fiabilité** : demande de relance avec **bail** et reprise, état de publication par cible, e-mail à issue incertaine marqué (`UNCERTAIN`), aucun doublon de publication.

## Ce qu'il fait
- **Tableaux de bord** : `/v1/dashboard/summary`, `/sales-series`, `/pipeline`.
- **Alertes** (ADR-033) : `/v1/alerts`, `/v1/alert-incidents` (accuser réception, affecter, commenter, différer, écarter avec motif) ; la **condition** de l'alerte (décidée par le moteur) reste distincte de son **traitement** (décidé par l'équipe). Types : stock bas, saturation d'entrepôt, échecs de paiement, pic de commandes.
- **Types d'alerte** : `LOW_STOCK`, `WAREHOUSE_SATURATION`, `PAYMENT_FAILURE`, `ORDER_SPIKE`, `CART_ABANDONED` (ADR-039, migration V9 ; traitée par l'administration, lue par l'analyse, équipe responsable : ventes).
- **Abonnements d'équipe** : `/v1/alert-subscriptions`.
- **Worker de notifications** : vide la file `notification_outbox` et envoie les e-mails au serveur de **capture** (Mailpit) ; reprises bornées, état explicite (`PENDING`, `SENT`, `FAILED`, `UNCERTAIN`…). Aucun envoi réel.
- **Rapport hebdomadaire** (ADR-035) : `/v1/reports/weekly-revenue` (historique, consultation, exports PDF, CSV, XLSX, demande de relance) ; le calcul est fait par Airflow et Spark.
- **Propriété des règles** (ADR-034) : les tables `alert_rule_engines` et `alert_rule_ownership` décident quel moteur (Spark ou Flink) écrit chaque alerte.

## Sécurité
Jeton Keycloak ; administration, logistique et analyse lisent les alertes, seules l'administration et la logistique agissent ; l'analyse ne voit pas les destinataires des rapports ; ventes, catalogue, clients et livreurs n'ont aucun accès (testé).

## Configuration
`INSIGHTS_PG_HOST`, `INSIGHTS_PG_PORT`, `INSIGHTS_PG_PASSWORD`, `INSIGHTS_ISSUER`, `INSIGHTS_JWKS_URL` ; worker : `INSIGHTS_NOTIFY_TRANSPORT` (`capture` par défaut), `INSIGHTS_SMTP_*`, `INSIGHTS_PUBLIC_URL`, port des mesures `INSIGHTS_METRICS_PORT` (9110).

## Santé et mesures
`GET /health/live`, `GET /health/ready`, `GET /metrics`. Le worker publie la file par état, l'âge du plus ancien message, les issues d'envoi et son dernier tour réussi (ADR-037).

## Lancer et tester
```bash
docker compose --profile core --profile data up -d --build insights-service notification-worker mailpit
docker compose --profile core build migrate-analytics && docker compose --profile core run --rm migrate-analytics   # migrations
cd Backend/services/insights-service && ../../../.venv/Scripts/python -m pytest tests/unit -q
.venv/Scripts/python -m pytest tests/integration/data -q -p no:cacheprovider      # pile réelle (long)
```

## Chiffre d'affaires mensuel (ADR-043, 2026-12-18)
`GET /v1/reports/monthly-revenue?month=AAAA-MM` (+ `/file` en CSV), rôles `admin` et `analyst`. Somme des **jours du mois** pris dans les rapports hebdomadaires **courants** (mêmes définitions, aucun second calcul) ; les jours sans rapport sont listés et le total est dit partiel, jamais complété par des zéros. Logique pure : `app/services/monthly_revenue.py`.

## Fiabilité des rapports (migration V11)
Tables `weekly_report_publications` (état par cible Delta), bail des demandes de relance, états d'e-mail `SENDING`/`UNCERTAIN`, `curated_progress`, `ingest_gaps`, `pipeline_generation`, `stock_snapshot_manifests`. Détails : `docs/runbooks-lac.md`.

## Voir aussi
ADR-033 à ADR-037, `docs/runbooks/alertes-et-notifications.md`, `docs/runbooks/rapport-hebdomadaire.md`, `docs/runbooks/flink-alertes.md`.
