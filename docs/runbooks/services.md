# Runbook — services Java (Spring Boot 4.1.2, Java 21)

Projet Maven multi-modules dans `Backend/services/` : `reloop-common` (sécurité OIDC, erreurs Problem, idempotence, outbox), `stock-service`, `payment-service`, `orders-service`, `api-gateway` (ancienne gateway Spring : la gateway publique est maintenant NGINX, voir `docs/architecture/gateway.md`).
Le JDK local est en version 17 : **tout est compilé et exécuté dans Docker** (image `maven:3.9-eclipse-temurin-21` pour la compilation, `eclipse-temurin:21-jre` pour l'exécution, Java 21.0.13 constaté).
Wrapper Maven : `Backend/services/mvnw` (Maven 3.9.9).

## Démarrer
```bash
python scripts/setup.py
docker compose --profile core up -d --build     # bases, migrations, Keycloak, catalog-service, inventory, payment, orders
docker compose --profile core ps                # tous « healthy »
```
Ports (127.0.0.1) : **gateway 18081** (`GATEWAY_PORT`, 8080 pris par un `httpd` local), orders 8001, inventory 8002, payment 8003, catalog 8004, Keycloak 18080. Les clients passent par la gateway ; les ports des services servent aux tests et au diagnostic. Santé : `/actuator/health/liveness` et `/actuator/health/readiness`.

## Compiler / tester sans Compose
```bash
docker run --rm -v "$PWD/services:/w" -v reloop-m2:/root/.m2 -w /w maven:3.9-eclipse-temurin-21 ./mvnw -B -ntp -DskipTests package
.venv/Scripts/python -m pytest tests/integration/services -q      # boîte noire sur les conteneurs réels (~6 min)
```
Les tests d'intégration sont écrits en Python et visent les conteneurs réels (vrais Keycloak et PostgreSQL) : un mock ne prouverait pas la fiabilité transactionnelle.
Les tests créent leurs propres produits `RL-TST-*` et **purgent tout** ce qu'ils ont créé (rôles propriétaires), avant et après chaque module.

## Configuration (variables d'environnement)
| Variable | Rôle |
|---|---|
| `SPRING_DATASOURCE_URL/USERNAME/PASSWORD` | rôle PostgreSQL d'**exécution** du service (`*_svc`), jamais le superuser |
| `RELOOP_SECURITY_ISSUER` | issuer public attendu dans `iss` (jamais désactivé) |
| `RELOOP_SECURITY_JWKS_URI` | où récupérer les clés publiques (réseau Compose : `http://keycloak:8080/...`) |
| `RELOOP_ORDERS_CLIENT_SECRET` | secret du client confidentiel `reloop-orders-service` (généré par `setup.py`) |
| `RELOOP_SIMULATION_ENABLED` / `RELOOP_PAYMENTS_SIMULATION_ENABLED` | active `X-Simulate-*` (démo/tests ; **faux par défaut**) |
| `RELOOP_RESERVATION_TTL` | durée d'une réservation (défaut `PT30M`) |
| `RELOOP_READ_TIMEOUT_MS` | timeout de lecture des appels sortants d'orders (défaut 2000) |

## Flyway
Les migrations (`src/main/resources/db/migration`) sont appliquées par le job Compose avec le rôle **propriétaire** du schéma. Les services ont `spring.flyway.enabled=false`
(leur rôle d'exécution n'a pas le droit de créer des tables). Pour migrer depuis un service : `spring.flyway.enabled=true` avec `spring.flyway.user/password` = rôle `*_owner`.
`ddl-auto` n'est pas utilisé (pas de JPA).

## Exploiter
- `GET /v1/diagnostics` (admin, orders) : état des circuit breakers et sagas non terminées.
- Commande bloquée : `GET /v1/orders/{id}` → `saga.state`, `saga.next_action`, `saga.last_error`. Le réconciliateur la reprend seul (3 s) ; un retour du service en panne suffit.
- Journaux : JSON (format ECS) avec `correlation_id` ; refus 401/403 journalisés (logger `reloop.audit`), jamais de jeton ni de mot de passe.
- Réservations expirées : balayeur toutes les 15 s dans stock-service.

## Panne volontaire (démonstration)
```bash
docker compose --profile core stop stock-service     # les commandes restent PENDING (pas annulées), le circuit « inventory » s'ouvre
docker compose --profile core start stock-service    # la Saga reprend et aboutit seule
```
