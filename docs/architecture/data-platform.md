# Plateforme de données — architecture

```mermaid
flowchart LR
  subgraph Services métier
    ORD[orders-service] --> OO[(outbox)]
    INV[stock-service] --> IO[(outbox)]
    PAY[payment-service] --> PO[(outbox)]
  end
  OO & IO & PO --> RELAY[outbox-relay<br/>at-least-once]
  GEN[event-generator<br/>synthétique] --> K
  RELAY --> K{{Kafka<br/>3 topics × 3 partitions}}
  K --> SPARK[Spark Structured Streaming<br/>4 requêtes + checkpoints]
  SPARK --> MINIO[(MinIO / Delta<br/>raw · staging · curated · consumption)]
  SPARK --> PG[(PostgreSQL<br/>schéma analytics)]
  PG --> INS[insights-service] --> GW[api-gateway] --> ADM[back-office]
  SPARK -. métriques .-> PROM[Prometheus] --> GRAF[Grafana]
  K -. kafka-exporter .-> PROM
  GW & ORD & INV & PAY -. traces OTLP .-> OTEL[collecteur] --> TEMPO[Tempo] --> GRAF
```

## Topics Kafka
`reloop.orders.events`, `reloop.inventory.events`, `reloop.payments.events` — 3 partitions, rétention 7 j, clé = `aggregate_id`, valeur = enveloppe `Backend/contracts/events/envelope.v1.json`, en-têtes `event_type` et `source`.

## Requêtes de streaming
| Requête | Lit | Écrit | Rôle |
|---|---|---|---|
| `raw_events` | Kafka | `raw/events` + `analytics.ingest_offsets` | copie brute, offsets pour mesurer le retard |
| `process_events` | `raw/events` | `staging/events_valid`, `staging/quarantine`, `curated/events` | validation, quarantaine, déduplication par `event_id` |
| `windows_1m` | `curated/events` | `consumption/{sales,payments}_by_minute`, `analytics.{sales,payments}_by_minute`, alertes ORDER_SPIKE / PAYMENT_FAILURE | fenêtres d'1 min, watermark 10 min |
| `stock_levels` | `curated/events` | `consumption/{stock_levels,alerts}`, `analytics.{stock_levels,alerts}` | stock recalculé depuis les deltas, alerte LOW_STOCK |

## Règles d'alerte du pipeline (variables d'environnement de `spark-streaming`)
| Alerte | Règle | Extinction |
|---|---|---|
| `LOW_STOCK` | disponible (physique − réservé, reconstitué) ≤ `LOW_STOCK_UNITS` (5) | quand le disponible repasse au-dessus |
| `ORDER_SPIKE` | ≥ `ORDER_SPIKE_PER_MIN` (30) commandes dans une minute | 30 min (temps événementiel) après la fenêtre |
| `PAYMENT_FAILURE` | ≥ `PAYMENT_FAILURE_MIN` (3) refus **et** refus ≥ acceptations dans une minute | idem |
| `WAREHOUSE_SATURATION` | **non calculée par le pipeline** (la capacité d'entrepôt n'est pas dans les événements) ; le back-office l'affiche à partir de l'API entrepôts | — |
| `CART_ABANDONED` | dernier `cart.updated` d'un client : ≥ 1 article, ≥ 30 min, sans `order.created` ensuite, < 24 h (ADR-039) ; évalué toutes les 30 s par le fil `cart-watch` (module `cart_abandonment.py`) | quand le client commande, vide ou modifie son panier |

## Qualité
Rejets (quarantaine) : `JSON_INVALIDE`, `EVENT_ID_INVALIDE`, `EVENT_TYPE_INCONNU`, `SCHEMA_VERSION_INVALIDE`, `OCCURRED_AT_INVALIDE`, `OCCURRED_AT_DANS_LE_FUTUR`, `AGGREGATE_ID_MANQUANT`, `CORRELATION_ID_MANQUANT`, `PAYLOAD_INVALIDE`, `PAYLOAD_<CHAMP>_INVALIDE`.
Compteurs cumulés par requête dans `analytics.pipeline_status` : valides, invalides, doublons écartés, tardifs (`ingested_at − occurred_at > 10 min`, **le jeu de démonstration initial est donc compté « en retard »**).

## Schéma `analytics` (PostgreSQL, migrations dans `Backend/services/insights-service/db/migration`)
`sales_by_minute`, `payments_by_minute`, `stock_levels` (colonne générée `available`), `alerts` (clé déterministe → idempotent), `pipeline_status` (+ signe de vie), `ingest_offsets`.
Rôles : `analytics_owner` (migrations), `analytics_writer` (upserts du pipeline, ni DELETE ni DDL), `insights_svc` (SELECT seulement) ; aucun ne lit les schémas des autres services (testé).

## Orchestration : Apache Airflow (2026-12-09, ADR-029)
Profil Compose `orchestration` (à la demande, environ 1,4 Go) : `python scripts/up.py --orchestration` ou
`docker compose --profile core --profile data --profile orchestration up -d`. Interface : `http://127.0.0.1:18085` (sans authentification, boucle locale seulement).
Deux DAGs de **supervision en lecture seule** (`Backend/data/airflow/dags/`) : `reloop_pipeline_monitor` (toutes les 5 minutes : topics Kafka, application et quatre requêtes
de Spark Structured Streaming) et `reloop_event_contract_check` (toutes les 15 minutes : derniers messages de chaque topic contre `envelope.v1.json`). Airflow ne démarre ni n'arrête
le streaming. Nouveaux types d'événements : `order.cancelled` et `payment.refunded` (contrat et pipeline).
