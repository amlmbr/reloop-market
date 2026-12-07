# Vue d'ensemble : services, technologies, liens d'API, données

Tout ce qui suit est **réellement déployé par `compose.yaml`** (profils `core`, `data`, `observability`, `batch`). Les ports sont publiés sur `127.0.0.1` uniquement.

## 1. Services applicatifs et technologies

| Service | Rôle | Langage / framework | Port | Données | Image |
|---|---|---|---|---|---|
| **api-gateway** | point d'entrée unique : contrôle du jeton (`auth_request`), limitation d'appels par utilisateur, retrait des en-têtes d'identité forgés, CORS, routage | **NGINX Open Source 1.28.3** (`Backend/gateway`) | `18081` (→ 8080) | aucune (compteurs en mémoire partagée de NGINX) | `reloop-api-gateway:nginx-1.28.3` |
| **gateway-auth-service** | valide le JWT Keycloak pour NGINX (signature, algorithme, exp/nbf, issuer, audience) ; ne décide d'aucun droit | Python 3.12 · FastAPI · PyJWT | interne `8009` (non publié) | aucune (cache JWKS en mémoire) | `reloop-gateway-auth-service` |
| **auth-service** | connexion, jetons, déconnexion, profil et rôles : façade devant Keycloak, sans mot de passe ni secret | Python 3.12 · FastAPI | `8008` | aucune | `reloop-auth-service` |
| **orders-service** | clients commerciaux, commandes, **Saga orchestrée** (réservation → paiement → compensation), idempotence, outbox | Java 21 · Spring Boot 4.1.2 · Resilience4j 2.3.0 · JDBC | `8001` | PostgreSQL schéma `orders` | `reloop-orders-service` |
| **stock-service** | entrepôts, stock, réservations, mouvements, **exemplaires physiques** et contrôles qualité | Java 21 · Spring Boot 4.1.2 · JDBC | `8002` | PostgreSQL schéma `inventory` | `reloop-stock-service` |
| **payment-service** | paiement **simulé** (succès / refus / résultat inconnu), jamais de double débit | Java 21 · Spring Boot 4.1.2 | `8003` | PostgreSQL schéma `payments` | `reloop-payment-service` |
| **catalog-service** | catalogue GraphQL (lecture, création, version optimiste, archivage) | Python 3.12 · FastAPI · Strawberry GraphQL · pymongo | `8004` | MongoDB `reloop_catalog` | `reloop-catalog-service` |
| **repairs-service** | demandes de réparation, **correspondance de pièces expliquée**, validation utilisateur, réservation d'exemplaire | Python 3.12 · FastAPI · psycopg (pool) | `8006` | PostgreSQL schéma `repairs` | `reloop-repairs-service` |
| **assistant-service** | assistant interne (outils, sources, actions d'interface), secours local Llama, brouillons d'achat approuvables | Python 3.12 · FastAPI · psycopg · Ollama (hôte) | `8007` | PostgreSQL schéma `assistant` | — (agit avec le jeton de l'utilisateur) |
| **insights-service** | indicateurs, alertes en direct, état du pipeline (lecture seule) | Python 3.12 · FastAPI · psycopg | `8005` | PostgreSQL schéma `analytics` (SELECT seulement) | `reloop-insights-service` |
| **Frontend/apps/customer** | boutique client (web + mobile) | Expo SDK 58 · React Native 0.88 · React 19 · react-native-web · expo-router · TanStack Query 5 | `8081` (web exporté) | — | fichiers statiques |
| **Frontend/apps/admin** | back-office (web) | idem (React Native Web) | `8082` (web exporté) | — | fichiers statiques |

## 2. Infrastructure et plateforme de données

| Composant | Rôle | Technologie / version | Port |
|---|---|---|---|
| **Keycloak** | identité : OIDC, PKCE, rôles, comptes de service | Keycloak 26.8.1 (base PostgreSQL dédiée `keycloak`) | `18080` |
| **PostgreSQL** | un schéma + deux rôles (propriétaire / exécution) par service | PostgreSQL 16.6 · migrations **Flyway** 11.3.4 | `55432` |
| **MongoDB** | catalogue (attributs variables par catégorie) | MongoDB 7.0.16 | `57017` |
| **outbox-relay** | publie les outbox des services dans Kafka (at-least-once) | Python 3.12 · confluent-kafka | — |
| **Kafka** | bus d'événements (4 topics × 3 partitions) | Apache Kafka 4.3.2 (KRaft) | `19092` |
| **Spark** | validation, quarantaine, déduplication, fenêtres, stock, alertes | Spark 4.0.5 (PySpark) · Delta Lake 4.0.1 | `14040` (UI) |
| **MinIO** | stockage objet, 4 zones (raw, staging, curated, consumption) | MinIO RELEASE.2025-10-15 (compilé) | `19000` · console `19001` |
| **Prometheus / Grafana** | métriques, tableaux de bord, alertes | Prometheus 3.15.1 · Grafana 13.2.5 · kafka-exporter | `19090` · `13000` |
| **OpenTelemetry / Tempo** | traces distribuées | agent Java 2.33.1 · collecteur 0.164.0 · Tempo 2.10.10 | — |

## 3. Qui appelle qui, et comment

| De → Vers | Protocole | Contrat | Authentification | Remarque |
|---|---|---|---|---|
| apps → **Keycloak** | OIDC Authorization Code + **PKCE S256** | `/.well-known/openid-configuration` | — (client public, sans secret) | jetons en mémoire ; renouvellement unique en vol |
| apps → **api-gateway (NGINX)** | HTTPS/HTTP · **REST JSON** `/v1/…` et **GraphQL** `/v1/catalog/graphql` | `Backend/contracts/openapi/reloop-api.v1.yaml`, `Backend/contracts/graphql/catalog.graphql` | `Authorization: Bearer` (access token) | erreurs `application/problem+json` avec `correlation_id` |
| api-gateway → **gateway-auth-service** (sous-requête `auth_request`) | HTTP interne `GET /validate` | — | l'en-tête `Authorization` ; le corps métier n'est pas transmis | 204 / 401 / 503 (échec fermé), délai 3 s |
| api-gateway → orders / inventory / payment / repairs / insights | REST | OpenAPI | **le même jeton** est transmis ; chaque service le revalide (JWKS) | limitation : rafale 60, 20/s par utilisateur ; aucune reprise automatique |
| api-gateway → catalog-service | GraphQL sur HTTP | SDL | idem | — |
| **orders-service → stock-service** | REST (`reserve`, `confirm`, `release`, `consume`) | OpenAPI | jeton **Client Credentials** `reloop-orders-service` | Resilience4j : délai, circuit breaker, bulkhead, retry limité aux opérations idempotentes |
| **orders-service → payment-service** | REST (`POST /v1/payments`) | OpenAPI | idem | un délai dépassé n'est **jamais** un refus (état « inconnu », réconciliation) |
| orders-service → catalog-service | GraphQL | SDL | idem | prix et état des produits lus au moment de la commande |
| **repairs-service → catalog-service** | GraphQL | SDL | Client Credentials `reloop-repairs-service` | compatibilités documentées |
| **assistant-service → api-gateway** | REST (jeton Keycloak de l'utilisateur rejoué) | OpenAPI | jeton de l'utilisateur (aucun compte technique) | outils en lecture avec les droits de l'appelant |
| **assistant-service → Ollama / Azure Foundry** | HTTP (`/api/chat` ; déploiement de modèle) | — | aucune / identité Azure (jamais le jeton Keycloak) | génération ; Azure jamais exécuté |
| **repairs-service → stock-service** | REST (`/v1/inventory/units…`, `reserve`, `release`, `install`) | OpenAPI | idem | réservation seulement après l'acceptation du client |
| **tous les services → Keycloak** | HTTP (JWKS) | — | — | signature, `iss`, `aud`, `exp`, type de jeton |
| insights-service → PostgreSQL `analytics` | SQL (lecture) | — | rôle `insights_svc` (SELECT) | ne lit aucune table d'un autre service |
| services → PostgreSQL / MongoDB | JDBC · psycopg · pymongo | migrations Flyway | un rôle d'exécution par service | `search_path` fixé par rôle ; aucune lecture croisée (testé) |

## 4. Flux d'événements (asynchrone)

| Étape | Mécanisme | Détail |
|---|---|---|
| 1. écriture | **outbox transactionnelle** | l'événement est écrit avec la donnée métier, dans la même transaction (orders, inventory, payments, repairs) |
| 2. publication | **outbox-relay** → Kafka | `reloop.orders.events`, `reloop.inventory.events`, `reloop.payments.events`, `reloop.repairs.events` ; clé = `aggregate_id` |
| 3. traitement | **Spark Structured Streaming** | `raw` → `staging` (+ quarantaine) → `curated` (dédupliqué) → `consumption` + PostgreSQL `analytics` |
| 4. lecture | **insights-service** → gateway → back-office | indicateurs, alertes, fraîcheur |

Types d'événements (contrat `Backend/contracts/events/envelope.v1.json`) : `order.created`, `reservation.created`, `stock.movement`, `payment.succeeded`, `payment.declined`, `unit.received`, `unit.quality_checked`, `unit.reserved`, `unit.released`, `unit.installed`, `repair.requested`, `repair.matched`, `repair.accepted`, `repair.completed`, `repair.cancelled`.

## 5. Propriété des données

| Donnée | Propriétaire (écrit) | Lecteurs autorisés |
|---|---|---|
| commandes, clients, Saga | orders-service (`orders_svc`) | orders-service seul |
| stock, réservations, mouvements, exemplaires | stock-service (`inventory_svc`) | stock-service seul |
| paiements, tentatives | payment-service (`payments_svc`) | payment-service seul |
| demandes de réparation, propositions | repairs-service (`repairs_svc`) | repairs-service seul |
| catalogue | catalog-service (`catalog_svc`) | catalog-service seul |
| projections analytiques | pipeline Spark (`analytics_writer`) | insights-service (`insights_svc`, lecture) |
| identités, rôles | Keycloak | tous, par le jeton |

## 6. Rôles et accès (résumé)

| Rôle | Boutique | Back-office |
|---|---|---|
| `customer` | catalogue, panier, commandes, **ses** réparations | refusé |
| `sales` | — | commandes (lecture, création), réparations (décider pour le client), clients |
| `logistics` | — | commandes (faire avancer), stock, mouvements, **exemplaires** (réception, contrôle), clôturer une réparation |
| `analyst` | — | lecture : commandes, stock, indicateurs, alertes, réparations |
| `catalog_manager` | — | catalogue (écriture), stock et exemplaires (lecture) |
| `admin` | — | tout, y compris diagnostics (circuits, Sagas) |
| `service_account` | — | appels techniques entre services (jamais depuis un navigateur) |

## 7. Structure du dépôt

| Dossier | Contenu |
|---|---|
| `Frontend/apps/customer`, `Frontend/apps/admin` | interfaces Expo / React Native Web |
| `Frontend/packages/` | `design-tokens` (couleurs, contrastes testés), `ui` (composants et graphiques), `api-client`, `auth` (OIDC), `shared-types` (**générés depuis l'OpenAPI**) |
| `Backend/services/` | services métier de base : `reloop-common` (sécurité, idempotence, outbox), `orders-service`, `stock-service`, `payment-service`, `api-gateway` (ancienne gateway Spring, conservée : retour arrière) (Java) ; `catalog-service`, `insights-service`, `gateway-auth-service` (Python) ; `Backend/gateway/` : configuration NGINX |
| `Backend/innovations/` | services **innovants** : `repairs-service` (A1, A3, A4, A5, A8), `assistant-service` (A6, A9) ; fiches A1 à A10 dans `docs/innovations/` |
| `Backend/data-platform/` | `outbox-relay`, `streaming` (Spark), `event-generator`, `minio`, `catalog` (catalogue de données) |
| `Backend/infrastructure/` | `keycloak` (realm, thème), `observability` (Prometheus, Grafana, OTel, Tempo) |
| `Backend/database/` | amorçage PostgreSQL, validateur MongoDB, **jeux de données de démonstration** |
| `Backend/contracts/` | OpenAPI, GraphQL SDL, enveloppe d'événement |
| `tests/` | `integration` (db, auth, services, repairs, data), `contract`, `e2e` (Playwright) |
| `scripts/` | installation, remise à zéro, sauvegarde/restauration, dictionnaire |
| `docs/` | ADR, architecture, runbooks, preuves d'exécution, matrice d'exigences |
