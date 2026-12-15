# Structure des dossiers et des services (refonte du 2026-11-20)

Cette page répond à « où est le code qui s'exécute ? ». Elle donne l'arborescence avant/après, l'équivalence avec l'arborescence attendue par le sujet, la convention de paquets des services Java et Python (inspirée du dépôt de référence `amlmbr/GestionSurveillance`), et la liste des fichiers déplacés. Décisions : [ADR-012](../adr/ADR-012-structure-des-services.md). Preuves d'exécution : `docs/evidence/refonte-structure-20261120/RAPPORT.md`.

## 1. Arborescence (depuis le 2026-12-09)

`Backend/` contient tout ce qui tourne côté serveur (contrats, passerelle, services, données, observabilité, infrastructure) ; `Frontend/` contient les interfaces. Les services **innovants** (`repairs-service`, `assistant-service`) sont dans `Backend/services/` avec les autres.

```text
reloop-market/
├── Backend/
│   ├── contracts/                     contrats d'abord : openapi/, graphql/catalog.graphql, events/, proto/ (gRPC)
│   ├── gateway/                       API Gateway NGINX (routes, limitation d'appels, CORS)
│   ├── services/                      TOUS les services (Maven multi-modules pour Java : pom.xml, mvnw, .mvn/)
│   │   ├── reloop-common/             module partagé Java : sécurité JWT, erreurs, idempotence, outbox
│   │   ├── orders-service/            Commandes + Saga + annulation + ticket de livraison (com.reloop.orders)
│   │   ├── stock-service/             Stock, entrepôts, exemplaires (com.reloop.stock)
│   │   ├── payment-service/           Paiement et remboursement simulés (com.reloop.payment)
│   │   ├── catalog-service/           Catalogue GraphQL (FastAPI + Strawberry, MongoDB)
│   │   ├── insights-service/          Indicateurs et alertes (FastAPI, schéma analytics)
│   │   ├── auth-service/              façade de connexion devant Keycloak (FastAPI)
│   │   ├── gateway-auth-service/      validateur JWT de la gateway NGINX (FastAPI)
│   │   ├── repairs-service/           innovation A1–A5, A8 (réparations, rapprochement, plan d'achats, prévision)
│   │   └── assistant-service/         innovation A6, A9 (assistant interne, RAG, brouillons d'achat)
│   ├── data/                          outbox-relay/, streaming/ (Spark/Delta), airflow/, minio/, event-generator/, catalog/, database/ (SQL, MongoDB, graines)
│   ├── observability/                 Prometheus, Grafana, Tempo, OpenTelemetry
│   └── infrastructure/                keycloak/ (realm + thème), grpc/ (certificats), k8s/
├── Frontend/
│   ├── apps/customer/  apps/admin/    boutique (front-office) et back-office (Expo Router, React Native Web)
│   └── packages/                      design-tokens, ui, api-client, auth, shared-types
├── docs/                              architecture/, adr/, innovations/ (fiches A1–A10), evidence/, soutenance/, runbooks/
├── tests/                             integration/ (db, auth, services, repairs, assistant, data), contract/, e2e/
├── ci/                                contrôle exécuté à chaque commit (hooks git)
├── scripts/                           up.py, run_tests.py, k8s.py, acceptance_*.py, outils
├── docker-compose.yml                 point d'entrée Docker Compose (profils core, data, observability, batch, orchestration)
└── README.md
```

### Ce qui a changé le 2026-12-09 (redondances retirées)

| Avant | Après |
|---|---|
| `Backend/innovations/{repairs,assistant}-service` | `Backend/services/…` (un seul dossier pour tous les services) |
| `Backend/services/api-gateway` (ancienne passerelle Spring) | supprimé : doublon de `Backend/gateway` (NGINX) ; code dans l'historique Git |
| `Backend/database`, `Backend/data-platform/*`, `Backend/orchestration/airflow` | `Backend/data/{database, outbox-relay, streaming, minio, event-generator, catalog, airflow}` |
| `Backend/infrastructure/observability` | `Backend/observability` |
| `Backend/start-backend.*`, `Frontend/start-frontend.*`, `Backend/stop-backend.*` | `python scripts/up.py --backend` / `--frontend` / `--down` (et `start-all` / `stop-all` à la racine) |
| `Backend/README.md`, `Backend/innovations/README.md` | `Backend/services/README.md` |
| `compose.yaml`, `compose.replicas.yaml` | `docker-compose.yml`, `docker-compose.replicas.yml` |

Les preuves datées (`docs/evidence/`) et l'historique `docs/progress.md` gardent les anciens chemins : ils décrivent l'état au moment de l'exécution.

### Équivalence avec l'arborescence attendue par le sujet

| Attendu | Dans ReLoop | Remarque |
|---|---|---|
| `contracts/` | `Backend/contracts/` | `proto/` : contrat gRPC interne (ADR-021) |
| `services/<service>/` | `Backend/services/<service>/` | innovations comprises |
| `gateway/` | `Backend/gateway/` (NGINX) + `Backend/services/gateway-auth-service/` | l'ancien module Spring a été retiré (ADR-013) |
| `data/` | `Backend/data/` | ingestion, streaming Spark, orchestration Airflow, base de démonstration |
| `observability/` | `Backend/observability/` | |
| `ui/` | `Frontend/` | n'appelle que la gateway |
| `docs/innovations/A1…A10` | idem | |
| `ci/`, `.github/workflows/` | `ci/` (hook à chaque commit) et `.github/workflows/` | le workflow GitHub n'a **jamais tourné** (aucun dépôt distant) |
| `docker-compose.yml` | `docker-compose.yml` (à la racine) | |
| `mvnw`, `pom.xml` par service | un seul `mvnw` et un `pom.xml` parent dans `Backend/services/` | écart assumé : build multi-modules `-pl <module> -am` (ADR-012) |

## 2. Services Java : convention de paquets

Noms au singulier depuis le 2026-12-07 ([ADR-022](../adr/ADR-022-noms-du-cours-alembic-docker.md)) ; le tableau « Fichiers déplacés » ci-dessous garde les noms de la refonte du 2026-11-20.

Paquet racine `com.reloop.<domaine>` (avant : `fr.efrei.reloop.<domaine>`, tout à plat). Le nom du paquet suit le chemin et la classe `…Application` est à la racine du paquet : le scan Spring (`scanBasePackages = "com.reloop"`) couvre le service **et** le module partagé `com.reloop.common`.

| Rôle | Cours (supports) | Dépôt de référence | Paquet ReLoop Java | Contenu |
|---|---|---|---|---|
| Entrées HTTP | controller | `controllers` | `controller` | reçoit, valide, traduit en HTTP ; aucune logique métier |
| Objets d'API | dto | `dto` | `dto` | un fichier par objet : `…Request` en entrée, `…Response` en sortie ; jamais d'entité |
| Règles métier | service | `services` | `service` | **interface + `…Impl`** : transactions locales, Saga, idempotence |
| Accès aux données | repository | `repo` | `repository` | **Spring Data JPA** (`JpaRepository`) ; SQL explicite (`@Query`) pour les écritures atomiques ; aucune règle métier |
| Entités | entity | `entity` | `entity` | `@Entity` JPA (mappage explicite, jamais exposées par l'API) ; vues SQL en lecture seule |
| Conversion | mapper | — | `mapper` | entité ou projection → DTO (commandes, livraisons, paiements, réservations, exemplaires) |
| Appels aux autres services | client | — | `client` (orders) | catalogue, stock, paiement + jeton technique + résilience |
| Sécurité | security | `sec` | `security` | droits par route (`RouteRules`), identité (`Caller`) |
| Paramètres | config | — | `config` | `@ConfigurationProperties`, filtres techniques |
| Erreurs | exceptions | — | `exception` | erreurs propres au service (le reste est dans `reloop-common`) |
| Événements | events | — | `event` (dans `reloop-common`) | `OutboxWriter` : événement écrit dans la même transaction que la donnée |
| gRPC | grpc | — | `grpc` (stock) | serveur gRPC de stock-service ; clients : repairs (`app/clients/inventory_grpc.py`) et catalog (`app/clients/stock_grpc.py`) ([ADR-021](../adr/ADR-021-grpc-inventaire.md)) |

**JPA depuis l'[ADR-040](../adr/ADR-040-couches-jpa-et-lombok.md)** (2026-12-15, remplace le « pas de JPA » de l'[ADR-012](../adr/ADR-012-structure-des-services.md)) : entités `@Entity`, dépôts `JpaRepository`, interfaces de service, Lombok. Le schéma reste celui des migrations Flyway (jamais `ddl-auto` : `none` en exécution, `validate` dans les tests), les écritures atomiques gardent du SQL explicite écrit dans les dépôts. Détail, arborescence réelle, parcours Controller → Service → Repository et liste du SQL conservé : [structure-java-jpa.md](structure-java-jpa.md).

### Fichiers déplacés (Java)

| Service | Avant (`fr.efrei.reloop…`) | Après (`com.reloop…`) |
|---|---|---|
| reloop-common | `common/{ApiException, Problems, GlobalExceptionHandler}` | `common/exceptions/…` |
| | `common/CorrelationFilter` | `common/config/CorrelationFilter` |
| | `common/idempotency/IdempotencyService` | `common/services/IdempotencyService` |
| | `common/outbox/OutboxWriter` | `common/events/OutboxWriter` |
| | `common/security/{SecurityConfig, ProblemAuthHandlers, ReloopSecurityProperties, RouteRule}` | `common/sec/…` |
| orders-service | `OrdersController` | `controllers/OrderController` (+ `CustomerController`) |
| | `Dto` (12 records imbriqués) | `dto/` : `CreateOrderRequest`, `OrderLineRequest`, `OrderResponse`, `OrderLineResponse`, `OrderHistoryResponse`, `SagaResponse`, `OrderDetailResponse`, `OrderPageResponse`, `TransitionRequest`, `CreateCustomerRequest`, `CustomerResponse`, `CustomerPageResponse` |
| | `OrderService`, `CustomerService` | `Backend/services/OrderService`, `Backend/services/CustomerService` ; SQL → `repo/OrderRepository`, `repo/CustomerRepository` |
| | `saga/SagaEngine`, `saga/SagaReconciler` | `Backend/services/OrderSagaService`, `Backend/services/SagaReconciler` ; SQL → `repo/SagaRepository` ; état → `entity/SagaInstance` |
| | `downstream/Clients` | `clients/CatalogueClient`, `InventoryClient`, `PaymentClient`, `ServiceTokenProvider` |
| | `downstream/Downstream` | `clients/ResilientHttpClient`, `clients/DownstreamResponse`, `exceptions/TransientFailure`, `config/DownstreamProperties` |
| | `Routes`, `OrderService.hasRole` | `sec/RouteRules`, `sec/Caller` |
| stock-service | `InventoryController` | `controllers/InventoryController` (stock, réservations) + `controllers/UnitController` (exemplaires) |
| | `Dto` (22 records) | `dto/` : 9 `…Request`, 13 `…Response` |
| | `InventoryService`, `UnitService` | `Backend/services/…` ; SQL → `repo/StockRepository`, `ReservationRepository`, `UnitRepository` ; `mapper/ReservationMapper`, `UnitMapper` ; `entity/ReservationHead` |
| | planification (`@Scheduled` du contrôleur) | `Backend/services/ReservationSweeper` ; réglages → `config/ReservationProperties` |
| payment-service | `PaymentController`, `Dto`, `PaymentService`, `Routes` | `controllers/`, `dto/` (3), `services/`, `sec/RouteRules` ; `repo/PaymentRepository`, `entity/{Payment, PaymentAttempt}`, `mapper/PaymentMapper`, `config/PaymentProperties` |

## 3. Services Python : convention de dossiers

| Python (ReLoop) | Équivalent Java | Responsabilité | Présent dans |
|---|---|---|---|
| `routers/` | `controller` | entrées REST / GraphQL | catalog, insights, repairs, assistant |
| `schemas/` (Pydantic) | `dto` | modèles de requête | catalog, repairs, assistant (insights : réponses en dictionnaires) |
| `services/` | `service` | règles métier (+ algorithmes purs : rapprochement, recommandations, agent, outils) | tous |
| `clients/` | `client` | appels sortants (voisins, passerelle, fournisseurs de modèles, gRPC) | catalog (`stock_grpc.py`), repairs (`neighbours.py`, `inventory_grpc.py`), assistant (`gateway.py`, `providers/`) |
| `repositories/` | `repository` | SQL (psycopg) ou requêtes MongoDB | tous |
| `models/` | `entity` | modèles SQLAlchemy des tables du service ; les dépôts gardent un SQL explicite | repairs, assistant, insights |
| `alembic/` | `db/migration` (Flyway) | migrations de la base du service | repairs, assistant, insights |
| `security/` | `security` | jetons Keycloak, rôles, `Viewer`/`Caller` | tous |
| `core/` | `config` | `Settings`, journaux JSON, métriques, middleware de corrélation | tous |
| `exceptions/` | `exception` | erreurs du domaine + traduction en réponses Problem | tous |
| `graphql/` | — | schéma Strawberry : types, entrées, requêtes, mutations, permissions, contexte | catalog |

`main.py` ne fait plus que **câbler** (`create_app` / `app_factory`, point d'entrée inchangé : `uvicorn --factory app.main:app_factory`).

### catalog-service : `app/graphql/`

| Fichier | Rôle |
|---|---|
| `schema.py` | `strawberry.Schema(query, mutation, extensions)` (limites de profondeur, d'alias et de jetons) |
| `queries.py` · `mutations.py` | résolveurs : contrôle du droit, validation de la pagination, **délégation** à `CatalogService` |
| `product_types.py` · `inputs.py` | types de sortie et d'entrée (conformes à `Backend/contracts/graphql/catalog.graphql`) |
| `permissions.py` | `READERS` / `WRITERS` et fabrique `has_role` (contrôle **par opération**) |
| `context.py` · `errors.py` | contexte authentifié (401 avant exécution), traduction des erreurs du domaine en erreurs GraphQL typées |

Les résolveurs ne contiennent aucune règle : `Backend/services/catalog_service.py` décide (validation, publication, archivage, suppression d'un brouillon jamais commandé), `repositories/catalog_repository.py` n'exécute que les requêtes MongoDB. Contrôle de dérive : `tests/unit/test_validation_and_contract.py` compare le SDL exporté par Strawberry au contrat versionné dans les deux sens.

### Fichiers déplacés (Python)

| Service | Avant (`app/`) | Après |
|---|---|---|
| catalog-service | `config.py` | `core/config.py` |
| | `security.py` | `security/tokens.py` |
| | `schema.py` | `graphql/{product_types, inputs, context, permissions, errors, queries, mutations, schema}.py` |
| | `repository.py` | `repositories/catalog_repository.py` (Mongo) + `Backend/services/catalog_service.py` (règles) ; erreurs → `exceptions/errors.py` |
| | `validation.py` | `Backend/services/validation.py` + `schemas/product.py` |
| | `main.py` (journaux, métriques, middleware, santé) | `core/{logging_config, metrics, middleware}.py`, `routers/{health, catalog_graphql}.py` |
| insights-service | `config.py`, `security.py`, `metrics.py` | `core/config.py`, `security/tokens.py`, `core/metrics.py` |
| | `repository.py` | `repositories/analytics_repository.py` ; `default_range` → `Backend/services/indicators.py` |
| | `main.py` | `Backend/services/dashboard_service.py` (cas d'usage) + `Backend/services/indicators.py` (indicateurs purs), `routers/{dashboard, health}.py`, `exceptions/handlers.py`, `security/dependencies.py` |
| repairs-service | `service.py` | `Backend/services/repair_service.py` (cas d'usage) + `repositories/repair_repository.py` (SQL) ; `Viewer` → `security/viewer.py` |
| | `matching.py`, `multipart.py`, `part_recommendations.py`, `purchase_plan.py`, `demand_forecast.py` | `Backend/services/…` (calculs purs) ; cas d'usage dans `Backend/services/recommendation_service.py`, routes dans `routers/recommendations.py` (2026-12-08) |
| | `clients.py` | `clients/neighbours.py` ; `Upstream`, `Refused` → `exceptions/errors.py` |
| | `watcher.py`, `config.py`, `security.py` | `core/watcher.py`, `core/config.py`, `security/tokens.py` |
| | `main.py` | `routers/{repairs, health}.py`, `schemas/repair.py`, `exceptions/handlers.py`, `security/dependencies.py`, `core/{logging_config, metrics, middleware}.py` |
| assistant-service | `agent.py`, `tools.py`, `intents.py`, `docs.py`, `proposals.py`, `ui_routes.py`, `router.py` | `Backend/services/…` |
| | `repository.py` | `repositories/assistant_repository.py` ; `NotFound`, `Conflict` → `exceptions/errors.py` |
| | `providers/{base, foundry, ollama}.py`, `Gateway` (dans `tools.py`) | `clients/providers/…`, `clients/gateway.py` |
| | `config.py`, `metrics.py`, `security.py` | `core/config.py`, `core/metrics.py`, `security/tokens.py` |
| | `main.py` | `routers/{assistant, proposals, health}.py` (minces), `Backend/services/{conversation_service, proposal_service, task_runner}.py`, `schemas/assistant.py`, `security/dependencies.py` (`Caller`), `exceptions/handlers.py` (+ `Forbidden` → 403), `core/…` |

## 4. Propriété des données (dictionnaire des domaines)

Le dictionnaire détaillé des tables et contraintes est généré : [data-dictionary.md](data-dictionary.md). Qui possède quoi :

| Service | Stockage | Schéma ou collection | Rôle SQL / Mongo | Remarque |
|---|---|---|---|---|
| orders-service | PostgreSQL | `orders` (customers, orders, order_items, order_status_history, saga_instances, idempotency_keys, outbox_events) | `orders_svc` | seul écrivain ; appelle catalogue, stock, paiement par leurs API |
| stock-service | PostgreSQL | `inventory` (warehouses, stock, stock_movements, reservations, reservation_items, units, quality_checks, unit_events…) | `inventory_svc` | stock par entrepôt ; disponible = physique − réservé, jamais stocké |
| payment-service | PostgreSQL | `payments` (payments, payment_attempts) | `payments_svc` | paiement **simulé**, aucune donnée de carte |
| catalog-service | MongoDB | `reloop_catalog.catalog` (+ `counters`) | `catalog_svc` | prix en centimes ; `product_id` = lien applicatif vers PostgreSQL |
| repairs-service | PostgreSQL | `repairs` (repair_requests, repair_proposals, repair_events, idempotency_keys, outbox_events) | `repairs_svc` | dossiers et propositions ; appelle catalogue et stock |
| assistant-service | PostgreSQL | `assistant` (conversations, messages, tasks, tool_calls, ui_actions, provider_events, purchase_proposals, proposal_events) | `assistant_svc` | agit avec les droits de l'utilisateur ; aucun compte technique |
| insights-service | PostgreSQL | `analytics` (sales_by_minute, payments_by_minute, stock_levels, alerts, pipeline_status, ingest_offsets) — lecture seule | `insights_svc` (le pipeline écrit avec `analytics_writer`) | alimenté par le pipeline Spark ; ne lit aucune table d'un autre service |

Aucune clé étrangère entre schémas : `product_id`, `order_id` sont des références applicatives vérifiées par le code. Un rôle SQL n'a accès qu'au schéma de son service.

## 5. Garde d'architecture

`tests/contract/test_layering.py` (28 cas, sans réseau) vérifie à chaque exécution du niveau `contract` que : aucun routeur ou résolveur ne contient de SQL ni n'importe un dépôt ou un pilote ; aucun service Python n'importe FastAPI ou Starlette ; aucun module Java n'utilise plus `JdbcClient` (ADR-040), aucun contrôleur n'importe une entité JPA, `@Entity` seulement dans `entity/`, `ddl-auto: none` et `open-in-view: false` ; chaque paquet Java suit son chemin sous `com.reloop` ; la classe `…Application` est à la racine du paquet de chaque service.

## Orchestration (2026-12-09)
`Backend/data/airflow/` : `Dockerfile` (image officielle d'Airflow + client Kafka), `dags/` (`pipeline_monitor.py`, `event_contract_check.py` et `reloop_checks.py`, logique pure),
`tests/` (15 tests sans Airflow), `webserver_config.py` (démonstration locale sans authentification). Compose : services `airflow-*`, profil `orchestration`.
