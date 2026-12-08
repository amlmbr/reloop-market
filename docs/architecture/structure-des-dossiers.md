# Structure des dossiers et des services (refonte du 2026-11-20)

Cette page répond à « où est le code qui s'exécute ? ». Elle donne l'arborescence avant/après, l'équivalence avec l'arborescence attendue par le sujet, la convention de paquets des services Java et Python (inspirée du dépôt de référence `amlmbr/GestionSurveillance`), et la liste des fichiers déplacés. Décisions : [ADR-012](../adr/ADR-012-structure-des-services.md). Preuves d'exécution : `docs/evidence/refonte-structure-20261120/RAPPORT.md`.

## 1. Arborescence (après)

```text
reloop-market/
├── Backend/
│   ├── contracts/                     contrats d'abord : openapi/, graphql/catalog.graphql, events/, proto/ (gRPC)
│   ├── services/                      services de BASE du socle pédagogique (Maven multi-modules : pom.xml, mvnw, .mvn/)
│   │   ├── reloop-common/             module partagé Java : sécurité JWT, erreurs, idempotence, outbox
│   │   ├── api-gateway/               ancienne gateway Spring Cloud Gateway (conservée : retour arrière, profil rollback)
│   │   ├── gateway-auth-service/      validateur JWT de la gateway NGINX (FastAPI : routers, services, security, core, exceptions)
│   │   ├── auth-service/              façade de connexion devant Keycloak (FastAPI)
│   │   ├── orders-service/            Commandes + Saga          (com.reloop.orders)
│   │   ├── stock-service/             Stock, entrepôts, exemplaires (com.reloop.stock)
│   │   ├── payment-service/           Paiement simulé           (com.reloop.payment)
│   │   ├── catalog-service/           Catalogue GraphQL (FastAPI + Strawberry, MongoDB)
│   │   └── insights-service/          Indicateurs et alertes (FastAPI, schéma analytics)
│   ├── innovations/                   services INNOVANTS, séparés des services de base
│   │   ├── repairs-service/           A1–A5, A8 (réparations, rapprochement, plan d'achats, prévision)
│   │   └── assistant-service/         A6, A9 (assistant interne, brouillons d'achat)
│   ├── data-platform/                 générateur d'événements, relais d'outbox, Spark/Delta, MinIO, catalogue de données
│   ├── database/                      bootstrap SQL, MongoDB, graines de démonstration
│   └── infrastructure/                keycloak/ (realm + thème), observability/ (Prometheus, Grafana, Tempo, OTel), k8s/ (registre de services)
├── Frontend/
│   ├── apps/customer/  apps/admin/    boutique (front-office) et back-office (Expo Router, React Native Web)
│   └── packages/                      design-tokens, ui, api-client, auth, shared-types
├── docs/                              architecture/, adr/, innovations/ (fiches A1–A10), evidence/, soutenance/, runbooks/
├── tests/                             integration/ (db, auth, services, repairs, assistant, data), contract/, e2e/
├── ci/                                contrôle exécuté à chaque commit (hooks git)
├── scripts/                           up.py, run_tests.py, k8s.py, acceptance_*.py, outils
├── compose.yaml                       point d'entrée Docker Compose (profils core, data, observability, batch)
└── README.md
```

### Équivalence avec l'arborescence attendue par le sujet

| Attendu | Dans ReLoop | Remarque |
|---|---|---|
| `contracts/` | `Backend/contracts/` | `proto/` : contrat gRPC interne (implémenté, ADR-021) |
| `services/<service>/` | `Backend/services/<service>/` et `Backend/innovations/<service>/` | les innovations ne multiplient pas les services : 2 services Python au total |
| `gateway/` | **`Backend/gateway/`** (NGINX) + `Backend/services/gateway-auth-service/` | depuis le 2026-11-20 : NGINX Open Source ; l'ancien module Maven `api-gateway` reste pour le retour arrière |
| `apps/`, `packages/ui/` (équivalent de `ui/`) | `Frontend/apps/`, `Frontend/packages/ui/` | organisation conservée |
| `data/` | `Backend/data-platform/` | ingestion (générateur, relais), streaming (Spark), catalogue de données |
| `infrastructure/{postgres,mongodb,keycloak,minio}` | `Backend/database/{postgres,mongodb}`, `Backend/infrastructure/keycloak`, `Backend/data-platform/minio` | |
| `observability/` | `Backend/infrastructure/observability/` | |
| `docs/innovations/A1…A10` | `docs/innovations/A1-demandes-reparation` … `A10-fine-tuning` | déplacées depuis `Backend/innovations/fiches/` |
| `ci/`, `.github/workflows/` | `ci/` (hook exécuté à chaque commit du dépôt local) et `.github/workflows/` | le workflow GitHub n'a **jamais tourné** (aucun dépôt distant) |
| `docker-compose.yml` | `compose.yaml` | même rôle (nom Compose v2) |
| `mvnw`, `pom.xml` par service | un seul `mvnw` et un `pom.xml` parent dans `Backend/services/`, un `pom.xml` par module | écart assumé : build multi-modules `-pl <module> -am` (ADR-012) |

## 2. Services Java : convention de paquets

Noms au singulier depuis le 2026-12-07 ([ADR-022](../adr/ADR-022-noms-du-cours-alembic-docker.md)) ; le tableau « Fichiers déplacés » ci-dessous garde les noms de la refonte du 2026-11-20.

Paquet racine `com.reloop.<domaine>` (avant : `fr.efrei.reloop.<domaine>`, tout à plat). Le nom du paquet suit le chemin et la classe `…Application` est à la racine du paquet : le scan Spring (`scanBasePackages = "com.reloop"`) couvre le service **et** le module partagé `com.reloop.common`.

| Rôle | Cours (supports) | Dépôt de référence | Paquet ReLoop Java | Contenu |
|---|---|---|---|---|
| Entrées HTTP | controller | `controllers` | `controller` | reçoit, valide, traduit en HTTP ; aucune logique métier |
| Objets d'API | dto | `dto` | `dto` | un fichier par objet : `…Request` en entrée, `…Response` en sortie ; jamais d'entité |
| Règles métier | service | `services` | `service` | transactions locales, Saga, idempotence |
| Accès aux données | repository | `repo` | `repository` | **SQL explicite** via `JdbcClient` ; aucune règle métier |
| Entités | entity | `entity` | `entity` | **seulement** quand la ligne en base n'a pas la forme d'un objet d'API (payment, `SagaInstance`, `ReservationHead`) |
| Conversion | mapper | — | `mapper` | là où il y a assemblage (commandes, payment, réservations, exemplaires) |
| Appels aux autres services | client | — | `client` (orders) | catalogue, stock, paiement + jeton technique + résilience |
| Sécurité | security | `sec` | `security` | droits par route (`RouteRules`), identité (`Caller`) |
| Paramètres | config | — | `config` | `@ConfigurationProperties`, filtres techniques |
| Erreurs | exceptions | — | `exception` | erreurs propres au service (le reste est dans `reloop-common`) |
| Événements | events | — | `event` (dans `reloop-common`) | `OutboxWriter` : événement écrit dans la même transaction que la donnée |
| gRPC | grpc | — | `grpc` (stock) | serveur gRPC de stock-service ; clients : repairs (`app/clients/inventory_grpc.py`) et catalog (`app/clients/stock_grpc.py`) ([ADR-021](../adr/ADR-021-grpc-inventaire.md)) |

**Pas de JPA.** Les services écrivent du SQL explicite sur des tables créées par des migrations Flyway (le schéma est la référence, jamais `ddl-auto`). C'est pourquoi `entity` et `mapper` sont rares : les lectures de vues et de tables projettent directement des objets d'API. Le dépôt de référence (JPA, MySQL) n'est donc suivi que pour l'ossature des paquets, pas pour la persistance.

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
| | `OrderService`, `CustomerService` | `services/OrderService`, `services/CustomerService` ; SQL → `repo/OrderRepository`, `repo/CustomerRepository` |
| | `saga/SagaEngine`, `saga/SagaReconciler` | `services/OrderSagaService`, `services/SagaReconciler` ; SQL → `repo/SagaRepository` ; état → `entity/SagaInstance` |
| | `downstream/Clients` | `clients/CatalogueClient`, `InventoryClient`, `PaymentClient`, `ServiceTokenProvider` |
| | `downstream/Downstream` | `clients/ResilientHttpClient`, `clients/DownstreamResponse`, `exceptions/TransientFailure`, `config/DownstreamProperties` |
| | `Routes`, `OrderService.hasRole` | `sec/RouteRules`, `sec/Caller` |
| stock-service | `InventoryController` | `controllers/InventoryController` (stock, réservations) + `controllers/UnitController` (exemplaires) |
| | `Dto` (22 records) | `dto/` : 9 `…Request`, 13 `…Response` |
| | `InventoryService`, `UnitService` | `services/…` ; SQL → `repo/StockRepository`, `ReservationRepository`, `UnitRepository` ; `mapper/ReservationMapper`, `UnitMapper` ; `entity/ReservationHead` |
| | planification (`@Scheduled` du contrôleur) | `services/ReservationSweeper` ; réglages → `config/ReservationProperties` |
| payment-service | `PaymentController`, `Dto`, `PaymentService`, `Routes` | `controllers/`, `dto/` (3), `services/`, `sec/RouteRules` ; `repo/PaymentRepository`, `entity/{Payment, PaymentAttempt}`, `mapper/PaymentMapper`, `config/PaymentProperties` |
| api-gateway (**ancien**, retour arrière) | `CorsConfig`, `UpstreamHttpConfig` | `config/` |
| | `HeaderSanitizerFilter`, `RateLimitFilter` | `sec/` |
| | `UpstreamErrors` | `exceptions/` |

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

Les résolveurs ne contiennent aucune règle : `services/catalog_service.py` décide (validation, publication, archivage, suppression d'un brouillon jamais commandé), `repositories/catalog_repository.py` n'exécute que les requêtes MongoDB. Contrôle de dérive : `tests/unit/test_validation_and_contract.py` compare le SDL exporté par Strawberry au contrat versionné dans les deux sens.

### Fichiers déplacés (Python)

| Service | Avant (`app/`) | Après |
|---|---|---|
| catalog-service | `config.py` | `core/config.py` |
| | `security.py` | `security/tokens.py` |
| | `schema.py` | `graphql/{product_types, inputs, context, permissions, errors, queries, mutations, schema}.py` |
| | `repository.py` | `repositories/catalog_repository.py` (Mongo) + `services/catalog_service.py` (règles) ; erreurs → `exceptions/errors.py` |
| | `validation.py` | `services/validation.py` + `schemas/product.py` |
| | `main.py` (journaux, métriques, middleware, santé) | `core/{logging_config, metrics, middleware}.py`, `routers/{health, catalog_graphql}.py` |
| insights-service | `config.py`, `security.py`, `metrics.py` | `core/config.py`, `security/tokens.py`, `core/metrics.py` |
| | `repository.py` | `repositories/analytics_repository.py` ; `default_range` → `services/indicators.py` |
| | `main.py` | `services/dashboard_service.py` (cas d'usage) + `services/indicators.py` (indicateurs purs), `routers/{dashboard, health}.py`, `exceptions/handlers.py`, `security/dependencies.py` |
| repairs-service | `service.py` | `services/repair_service.py` (cas d'usage) + `repositories/repair_repository.py` (SQL) ; `Viewer` → `security/viewer.py` |
| | `matching.py`, `multipart.py`, `part_recommendations.py`, `purchase_plan.py`, `demand_forecast.py` | `services/…` (calculs purs) ; cas d'usage dans `services/recommendation_service.py`, routes dans `routers/recommendations.py` (2026-12-08) |
| | `clients.py` | `clients/neighbours.py` ; `Upstream`, `Refused` → `exceptions/errors.py` |
| | `watcher.py`, `config.py`, `security.py` | `core/watcher.py`, `core/config.py`, `security/tokens.py` |
| | `main.py` | `routers/{repairs, health}.py`, `schemas/repair.py`, `exceptions/handlers.py`, `security/dependencies.py`, `core/{logging_config, metrics, middleware}.py` |
| assistant-service | `agent.py`, `tools.py`, `intents.py`, `docs.py`, `proposals.py`, `ui_routes.py`, `router.py` | `services/…` |
| | `repository.py` | `repositories/assistant_repository.py` ; `NotFound`, `Conflict` → `exceptions/errors.py` |
| | `providers/{base, foundry, ollama}.py`, `Gateway` (dans `tools.py`) | `clients/providers/…`, `clients/gateway.py` |
| | `config.py`, `metrics.py`, `security.py` | `core/config.py`, `core/metrics.py`, `security/tokens.py` |
| | `main.py` | `routers/{assistant, proposals, health}.py` (minces), `services/{conversation_service, proposal_service, task_runner}.py`, `schemas/assistant.py`, `security/dependencies.py` (`Caller`), `exceptions/handlers.py` (+ `Forbidden` → 403), `core/…` |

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

`tests/contract/test_layering.py` (18 tests, sans réseau) vérifie à chaque exécution du niveau `contract` que : aucun routeur ou résolveur ne contient de SQL ni n'importe un dépôt ou un pilote ; aucun service Python n'importe FastAPI ou Starlette ; aucun contrôleur ou service Java n'utilise `JdbcClient` (le module `reloop-common`, infrastructure d'idempotence et d'outbox, en est exempté) ; chaque paquet Java suit son chemin sous `com.reloop` ; la classe `…Application` est à la racine du paquet de chaque service.
