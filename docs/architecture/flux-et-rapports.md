# Flux d'architecture et familles de rapports — état au 2026-12-18 (SHA `81dd17f` + corrections de l'audit en cours)

Ce document est fondé sur le **code actuel**, pas sur les schémas du dossier. Les écarts avec les schémas établis au SHA `13911293d755` sont listés en fin de document, pour l'auteur des dessins. Les preuves citées sont des fichiers ou des tests du dépôt.

## 1. Plan de données (qui envoie quoi, à qui, par quel protocole)

| # | Origine | Destination | Protocole | Contenu | Preuve |
|---|---|---|---|---|---|
| D1 | Navigateur (boutique 8081, back-office 8082) | passerelle NGINX 18081 | HTTPS/HTTP, REST + GraphQL, jeton JWT | requêtes métier ; **catalogue public sans jeton** (3 routes GET) | `Backend/gateway/routes.conf`, `tests/contract/test_gateway_config.py` |
| D2 | passerelle | orders, stock, payment, catalog, insights, repairs, assistant, auth | HTTP interne (noms résolus par le DNS du réseau) | routage par préfixe | `routes.conf` |
| D3 | orders-service | stock-service, payment-service | REST (jeton technique) | réservation, confirmation, paiement | `tests/integration/services/test_orders_service.py` |
| D4 | **catalog-service, repairs-service** | **stock-service** | **gRPC avec TLS mutuel** | disponibilité, réservations de réparation | `docs/requirements-matrix.md` (EXT-GRPC), `tests/integration/services/` |
| D5 | chaque service Java/Python | sa propre base (PostgreSQL : un schéma par service ; MongoDB : catalogue) | SQL / MongoDB | **propriété des données** : un service écrit seul dans son schéma | `docs/architecture/data-model.md` |
| D6 | chaque service | table `outbox_events` de sa base, dans la transaction de l'événement | SQL | événements métier | `reloop-common`, `OrderServiceImpl`, `CartServiceImpl` |
| D7 | `outbox-relay` | Kafka (topics `reloop.<domaine>.events`, 3 partitions, rétention 7 jours) | Kafka | enveloppes d'événements | `Backend/data/outbox-relay/` |
| D8 | Kafka | Spark Streaming (`spark-streaming`) | Kafka | consommation continue | `Backend/data/streaming/pipeline.py` |
| D9 | Spark Streaming | MinIO, **4 zones** `raw` → `staging` → `curated` → `consumption` | S3 (compte `spark_pipeline`) | Delta : copie brute, validé/quarantaine **pseudonymisés**, dédoublonné, agrégats | `pipeline.py`, `tests/integration/data/test_pipeline.py` |
| D10 | Spark Streaming | PostgreSQL schéma `analytics` | SQL (`analytics_writer`) | fenêtres par minute, niveaux de stock, offsets ingérés, **front de progression**, trous d'offsets | `V2`, `V11` (insights `alembic/sql`) |
| D11 | Kafka (stock) | Flink (`flink-alerts`) | Kafka | règle d'alerte « stock bas » (propriétaire de l'effet) | `Backend/data/flink-alerts/`, `tests/integration/data/test_rule_ownership.py` |
| D12 | **Airflow** (DAG hebdomadaire, **lundi 08:00 Europe/Paris**, `0 8 * * 1`) | `spark-submit weekly_revenue_job.py` sur une **version Delta `curated` figée** | processus local | calcul du rapport financier de la semaine civile précédente | `weekly_revenue_report.py`, `weekly_revenue_job.py` |
| D13 | job hebdomadaire | PostgreSQL `analytics` (rapports, fichiers PDF/CSV/XLSX, états de publication) puis MinIO `consumption` (tables Delta hebdomadaire et quotidienne) | SQL puis S3 (`lake_reporting`) | **pas une transaction distribuée** : état par cible, relance réparatrice | `weekly_report_publications` (V11), `reliability.py` |
| D14 | insights-service | navigateur (back-office, rôles admin/analyst) | REST | rapports hebdomadaires, **mensuel** (somme des jours des rapports hebdomadaires), alertes | `Backend/services/insights-service/app/routers/reports.py` |
| D15 | assistant-service | les API métier (droits de l'appelant) | REST par la passerelle | rapports `daily`, `weekly`, `on_demand` (circuit B) | `assistant-service/app/services/reporting.py` |
| D16 | orders-service | Mailpit (capture SMTP) puis, si activée, **une copie** vers une vraie boîte | SMTP | e-mails « commande confirmée » et « colis pris en charge » | `OrderMails`, `CustomerMailSender`, `tests/integration/services/test_emails_and_tracking.py` |
| D17 | notification-worker, Airflow | Mailpit (capture) | SMTP | e-mails d'alerte et de rapport hebdomadaire | `Backend/services/insights-service/app/worker.py`, `reloop_reporting/notify.py` |
| D18 | catalog-service | MinIO `product-images` (**compartiment séparé du lac**, compte `catalog_images`) | S3 | photographies de produits | `Backend/data/minio/images-policy.json`, `tests/integration/services/test_product_images.py` |
| D19 | navigateur du livreur | orders-service | REST | dernière position du livreur (pendant la livraison seulement) | `DeliveryServiceImpl.reportPosition` |
| D20 | navigateur du client | tile.openstreetmap.org | HTTPS | tuiles de la carte de suivi (service externe) | `Frontend/packages/ui/src/map.tsx` |

## 2. Plan de contrôle (qui pilote, qui surveille)

| Élément | Rôle | Remarque |
|---|---|---|
| Airflow `reloop_weekly_revenue_report` | calcule le rapport financier : lundi 08:00 Paris, semaine civile terminée (lundi 00:00 inclus → lundi suivant 00:00 exclu) | **la période ne vient pas de l'intervalle de données d'Airflow** (lundi 08:00 → lundi 08:00) |
| Airflow `reloop_weekly_revenue_requests` | chaque minute : reprend les demandes de relance (bail, rattachement au DagRun) | `reconcile` puis `forward` |
| Airflow `pipeline_monitor` (5 min), `event_contract_check` (15 min) | santé du pipeline, contrat d'enveloppe | **ils contrôlent, ils ne relancent pas** le flux Spark (service continu Compose) |
| Compose | lance et redémarre Spark Streaming, Flink, le relais d'événements | `restart` du service ; un trou d'offsets l'arrête (mode strict) |
| Prometheus, Grafana | métriques (pipeline, passerelle, services) | profil `observability` |
| Un contrôleur ne devient jamais propriétaire d'une règle d'alerte | la table `alert_rule_engines` désigne le moteur propriétaire de chaque type d'alerte | conservé tel quel |

## 3. Deux familles de rapports (à ne pas confondre)

| | **A. Rapport financier hebdomadaire** | **B. Rapports de l'assistant** |
|---|---|---|
| Moteur | job Spark lancé par Airflow | Python déterministe dans `assistant-service` (aucun total ne vient d'un modèle de langage) |
| Source | Delta `curated`, **version figée**, événements `payment.succeeded`, `payment.refunded`, `payment.declined`, `order.created` | API métier (commandes, réparations, stock) lues **avec les droits de l'appelant** |
| Période | **semaine civile précédente complète**, lundi 00:00 inclus → lundi suivant 00:00 exclu, Europe/Paris | `daily` = la **veille civile** ; `weekly` interactif = les **7 jours civils complets précédents** ; `weekly` **automatique** = la **semaine ISO précédente** ; `on_demand` = période nommée ou bornes (92 jours au plus) |
| Calendrier effectif | lundi 08:00 Paris (`0 8 * * 1`) + relance autorisée (admin) | ordonnanceur interne : heure par défaut **06:00 Paris** (`automation_report_hour = 6`), exige une identité de service ; la valeur effective de l'image en marche n'est pas relue ici |
| Chiffre d'affaires | **encaissements** : paiements confirmés − remboursements confirmés (centimes, devise de l'événement) | somme des `total_cents` des commandes aux statuts **`PAID`, `PREPARING`, `SHIPPED`, `DELIVERED`** |
| Annulations, remboursements | remboursements rattachés à **leur** date | une commande annulée n'est pas comptée ; aucun remboursement n'est déduit |
| Destinataires | `REPORT_RECIPIENTS` (capture Mailpit par défaut) | enregistrés avec l'automatisation de l'utilisateur |
| Résultat | PostgreSQL `weekly_revenue_reports` + fichiers PDF/CSV/XLSX + tables Delta `consumption` | JSON, PDF/CSV, brouillons d'actions (assistant) |
| **Mensuel** (nouveau) | somme des jours du mois pris dans les rapports A courants ; jours sans rapport listés, jamais comptés zéro | — |

**Pourquoi les deux chiffres diffèrent légitimement** : B compte une commande à sa date de **création**, dès qu'elle est payée, sans retrancher les remboursements ; A compte les **paiements à leur date de confirmation** et retranche les remboursements à leur date. Une commande créée dimanche soir et payée lundi est dans la semaine de sa création pour B, et dans la semaine du paiement pour A. L'égalité n'est pas forcée.

Fiches de définition d'indicateur (source, propriétaire, formule, grain, devise, taxes, statuts, bornes, fraîcheur, complétude) : `docs/evidence/audit-lac-20261218/fiches-indicateurs.md`.

## 4. Schémas (Mermaid)

```mermaid
flowchart LR
  subgraph Plan_de_donnees
    N[Navigateur] -->|REST/GraphQL + JWT| G[NGINX 18081]
    G --> O[orders] & S[stock] & P[payment] & C[catalog] & I[insights] & R[repairs] & A[assistant]
    C -. gRPC TLS .-> S
    R -. gRPC TLS .-> S
    O -->|REST| S
    O -->|REST| P
    O & S & P & R -->|outbox| K[(Kafka)]
    K --> SS[Spark Streaming]
    SS -->|S3 spark_pipeline| M[(MinIO: raw, staging, curated, consumption)]
    SS -->|SQL| PG[(PostgreSQL analytics)]
    K --> F[Flink alertes] --> PG
    C -->|S3 catalog_images| IMG[(MinIO product-images)]
    O -->|SMTP| MP[Mailpit]
  end
  subgraph Plan_de_controle
    AF[Airflow] -->|lundi 08:00 Paris| J[spark-submit hebdomadaire]
    J -->|version curated figée| M
    J -->|SQL puis S3 lake_reporting| PG
    J --> M
    AF -->|SMTP| MP
    PR[Prometheus] --> GR[Grafana]
  end
```

## 5. Écarts avec les schémas fondés sur `13911293d755` (à signaler à l'auteur des dessins)
Écarts **prouvés par le code actuel** (le contenu exact des anciens dessins n'a pas été relu ici : à comparer) :
1. Horaire du DAG financier : **lundi 08:00 Europe/Paris** pour la semaine civile précédente complète.
2. **Deux circuits de rapports** distincts (A financier, B assistant) et un **mensuel** dérivé de A.
3. **gRPC avec TLS mutuel** de catalog et repairs vers stock (en plus des appels REST d'orders).
4. **MinIO** : compartiment `product-images` séparé des 4 zones ; **comptes S3 séparés** (pipeline, rapports, maintenance, sauvegardes, images).
5. Catalogue public sans connexion ; profil et préférences du compte ; e-mails clients ; suivi du livreur sur carte (OpenStreetMap, service externe).
6. Lac : `curated_progress`, `ingest_gaps`, `pipeline_generation`, `weekly_report_publications`, manifestes de snapshot (migration V11, **appliquée seulement après reconstruction** : voir le rapport de clôture).
