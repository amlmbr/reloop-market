# Backend : tout ce qui tourne côté serveur

Le Backend est entièrement conteneurisé (`compose.yaml` à la racine). Il se compose de **services métier de base**, de **services innovants** séparés, d'une **plateforme de données temps réel** et de l'infrastructure (identité, observabilité).

## Contenu
| Dossier | Rôle |
|---|---|
| `gateway/` | **API Gateway NGINX Open Source** (point d'entrée public unique : routage, contrôle du jeton par `auth_request`, limitation d'appels, CORS). Voir `gateway/README.md`. |
| `services/` | Services métier de base : `gateway-auth-service` (validateur JWT de la gateway, Python), `auth-service` (façade Keycloak, Python), `api-gateway` (ancienne gateway Spring, conservée pour le retour arrière), `orders-service`, `stock-service`, `payment-service` (Java 21) ; `catalog-service`, `insights-service` (Python). Voir `services/README.md`. |
| `innovations/` | Services **innovants** : `repairs-service` (A1, A3, A4, A5, A8) et `assistant-service` (A6, A9) ; les fiches A1 à A10 sont dans `docs/innovations/`. Voir `innovations/README.md`. |
| `data-platform/` | `outbox-relay`, `streaming` (Spark Structured Streaming + Delta), `minio`, `event-generator`, `catalog` (catalogue de données). |
| `infrastructure/` | `keycloak` (realm, thème), `observability` (Prometheus, Grafana, OpenTelemetry, Tempo). |
| `database/` | Amorçage PostgreSQL (rôles, schémas), validateur MongoDB, **seeds** de démonstration, images de bases de démonstration. |
| `contracts/` | Contrats : `openapi/reloop-api.v1.yaml` (REST), `graphql/catalog.graphql`, `events/envelope.v1.json`. Les types du Frontend en sont générés. |

## Lancer le Backend
```powershell
powershell -ExecutionPolicy Bypass -File .\Backend\start-backend.ps1     # Windows
```
```bash
./Backend/start-backend.sh                                                   # Linux / macOS / Git Bash
```
Arrêter : `Backend\stop-backend.ps1` (ou `.sh`). Les données sont conservées.

## Qui appelle qui
Frontend → **api-gateway (NGINX)** (jeton JWT vérifié par `gateway-auth-service`) → services ; `orders` → `inventory` et `payment` (Saga) ; `repairs` → `catalog` et `inventory` ; `assistant` → gateway avec le jeton **de l'utilisateur** ; événements : services → outbox → Kafka → Spark → `insights`. Détail : `docs/architecture/services-overview.md`.

## Règles
Un schéma PostgreSQL et un rôle SQL par service ; aucune lecture croisée ; migrations Flyway jamais modifiées après application ; aucun secret dans Git ; paiement et fournisseurs **simulés**.
