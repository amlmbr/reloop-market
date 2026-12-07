# Catalogue de données (généré)

> Généré le 2026-11-24 08:19 UTC par `Backend/data-platform/catalog/gen_catalog.py` à partir des **métadonnées réelles** des tables Delta (MinIO). Ne pas éditer à la main : relancer le script.

## Lignage

```mermaid
flowchart LR
  subgraph Sources
    O[(orders.outbox_events)] --> R1[outbox-relay]
    I[(inventory.outbox_events)] --> R1
    P[(payments.outbox_events)] --> R1
    G[event-generator<br/>synthétique] --> K
  end
  R1 --> K{{Kafka<br/>reloop.*.events}}
  K -->|raw_events| RAW[raw/events]
  RAW -->|process_events| STG[staging/events_valid]
  RAW -->|process_events| Q[staging/quarantine]
  STG -->|insertion si absent par event_id| CUR[curated/events]
  CUR -->|windows_1m + watermark| SALES[consumption/sales_by_minute]
  CUR -->|windows_1m + watermark| PAY[consumption/payments_by_minute]
  CUR -->|stock_levels| STK[consumption/stock_levels]
  CUR -->|stock_levels| AL[consumption/alerts]
  CUR -->|spark-batch| DAY[consumption/orders_by_day]
  SALES --> PG[(PostgreSQL analytics)]
  PAY --> PG
  STK --> PG
  AL --> PG
  PG --> INS[insights-service] --> GW[api-gateway] --> ADM[Frontend/apps/admin]
```

## Tables

| Zone | Table | Lignes | Version | Fichiers | Taille | Rôle | Alimentée par |
|---|---|---:|---:|---:|---:|---|---|
| raw | `events` | 25418 | 3897 | 14 | 3.3 Mo | Copie brute des messages Kafka, jamais modifiée (valeur JSON telle quelle + métadonnées Kafka) | requête `raw_events` (Kafka) |
| staging | `events_valid` | 25146 | 2 | 5 | 2.8 Mo | Événements valides typés, doublons éventuels inclus | requête `process_events` (raw) |
| staging | `quarantine` | 272 | 2 | 4 | 34.8 Ko | Événements invalides avec la liste des motifs de rejet | requête `process_events` (raw) |
| curated | `events` | 24647 | 2 | 6 | 3.7 Mo | Événements valides dédupliqués par `event_id` : source de vérité analytique | requête `process_events` (staging) |
| consumption | `sales_by_minute` | 517 | 2 | 5 | 15.0 Ko | Commandes créées par minute (fenêtre + watermark 10 min) | requête `windows_1m` (curated) |
| consumption | `payments_by_minute` | 505 | 1 | 4 | 13.0 Ko | Paiements acceptés / refusés par minute | requête `windows_1m` (curated) |
| consumption | `stock_levels` | 3373 | 1 | 4 | 54.9 Ko | Stock reconstitué depuis les deltas de mouvements | requête `stock_levels` (curated) |
| consumption | `alerts` | 3373 | 1 | 3 | 103.2 Ko | Alertes (stock bas) et leur état | requête `stock_levels` (curated) |
| consumption | `orders_by_day` | — | — | — | — | Agrégat quotidien recalculé (batch de réconciliation) | job `spark-batch` (curated) — *absente : TableNotFoundError* |

## Schémas

### raw/events

`topic` PrimitiveType("string"), `kafka_partition` PrimitiveType("integer"), `kafka_offset` PrimitiveType("long"), `kafka_ts` PrimitiveType("timestamp"), `key` PrimitiveType("string"), `value` PrimitiveType("string"), `ingested_at` PrimitiveType("timestamp"), `ingest_date` PrimitiveType("date")

Partitionnement : ingest_date.

### staging/events_valid

`event_id` PrimitiveType("string"), `event_type` PrimitiveType("string"), `schema_version` PrimitiveType("integer"), `occurred_at` PrimitiveType("timestamp"), `aggregate_id` PrimitiveType("string"), `correlation_id` PrimitiveType("string"), `payload` PrimitiveType("string"), `synthetic` PrimitiveType("boolean"), `order_id` PrimitiveType("long"), `customer_code` PrimitiveType("string"), `total_cents` PrimitiveType("long"), `amount_cents` PrimitiveType("long"), `items_count` PrimitiveType("integer"), `product_id` PrimitiveType("integer"), `warehouse_id` PrimitiveType("long"), `quantity_delta` PrimitiveType("integer"), `reserved_delta` PrimitiveType("integer"), `movement_type` PrimitiveType("string"), `topic` PrimitiveType("string"), `kafka_partition` PrimitiveType("integer"), `kafka_offset` PrimitiveType("long"), `ingested_at` PrimitiveType("timestamp"), `is_late` PrimitiveType("boolean"), `batch_id` PrimitiveType("long")

Partitionnement : aucun.

### staging/quarantine

`value` PrimitiveType("string"), `reasons` ArrayType(PrimitiveType("string"), contains_null=True), `topic` PrimitiveType("string"), `kafka_partition` PrimitiveType("integer"), `kafka_offset` PrimitiveType("long"), `ingested_at` PrimitiveType("timestamp"), `quarantined_at` PrimitiveType("timestamp"), `batch_id` PrimitiveType("long")

Partitionnement : aucun.

### curated/events

`event_id` PrimitiveType("string"), `event_type` PrimitiveType("string"), `schema_version` PrimitiveType("integer"), `occurred_at` PrimitiveType("timestamp"), `aggregate_id` PrimitiveType("string"), `correlation_id` PrimitiveType("string"), `payload` PrimitiveType("string"), `synthetic` PrimitiveType("boolean"), `order_id` PrimitiveType("long"), `customer_code` PrimitiveType("string"), `total_cents` PrimitiveType("long"), `amount_cents` PrimitiveType("long"), `items_count` PrimitiveType("integer"), `product_id` PrimitiveType("integer"), `warehouse_id` PrimitiveType("long"), `quantity_delta` PrimitiveType("integer"), `reserved_delta` PrimitiveType("integer"), `movement_type` PrimitiveType("string"), `topic` PrimitiveType("string"), `kafka_partition` PrimitiveType("integer"), `kafka_offset` PrimitiveType("long"), `ingested_at` PrimitiveType("timestamp"), `is_late` PrimitiveType("boolean")

Partitionnement : aucun.

### consumption/sales_by_minute

`window_start` PrimitiveType("timestamp"), `orders` PrimitiveType("long"), `revenue_cents` PrimitiveType("long"), `items` PrimitiveType("long")

Partitionnement : aucun.

### consumption/payments_by_minute

`window_start` PrimitiveType("timestamp"), `succeeded` PrimitiveType("long"), `declined` PrimitiveType("long"), `succeeded_cents` PrimitiveType("long")

Partitionnement : aucun.

### consumption/stock_levels

`product_id` PrimitiveType("integer"), `warehouse_id` PrimitiveType("long"), `on_hand` PrimitiveType("long"), `reserved` PrimitiveType("long"), `last_event_at` PrimitiveType("timestamp")

Partitionnement : aucun.

### consumption/alerts

`alert_key` PrimitiveType("string"), `alert_type` PrimitiveType("string"), `severity` PrimitiveType("string"), `subject` PrimitiveType("string"), `message` PrimitiveType("string"), `raised_at` PrimitiveType("timestamp"), `active` PrimitiveType("boolean")

Partitionnement : aucun.

## Historique des transactions (3 dernières par table)

**raw/events**
- v3897 08:18:17 — WRITE
- v3896 15:50:56 — WRITE
- v3895 15:38:50 — WRITE

**staging/events_valid**
- v2 08:18:24 — WRITE
- v1 15:53:02 — WRITE
- v0 15:52:28 — CREATE TABLE

**staging/quarantine**
- v2 08:18:24 — WRITE
- v1 15:53:03 — WRITE
- v0 15:52:31 — CREATE TABLE

**curated/events**
- v2 08:18:26 — WRITE
- v1 15:53:06 — WRITE
- v0 15:52:32 — CREATE TABLE

**consumption/sales_by_minute**
- v2 08:18:34 — MERGE
- v1 15:53:14 — MERGE
- v0 15:52:33 — CREATE TABLE

**consumption/payments_by_minute**
- v1 15:53:17 — MERGE
- v0 15:52:33 — CREATE TABLE

**consumption/stock_levels**
- v1 15:53:14 — MERGE
- v0 15:52:34 — CREATE TABLE

**consumption/alerts**
- v1 15:53:20 — MERGE
- v0 15:52:34 — CREATE TABLE

## Voyage dans le temps (`curated/events`)

Delta conserve chaque version : on relit la table telle qu'elle était, sans copie de sauvegarde. Nombre de lignes à quelques versions :

| Version | Lignes |
|---:|---:|
| 0 | 0 |
| 1 | 24644 |
| 2 | 24647 |

```python
DeltaTable('s3://curated/events', version=N).to_pyarrow_table()   # état à la version N
# Spark : spark.read.format('delta').option('versionAsOf', N).load('s3a://curated/events')
```
