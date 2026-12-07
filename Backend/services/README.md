# Backend/services/ : microservices (un propriétaire par donnée)

| Service | Techno | Données | Rôle |
|---|---|---|---|
| `gateway-auth-service` | Python 3.12, FastAPI, PyJWT | aucune | valide le JWT pour `auth_request` de NGINX (la gateway publique est `Backend/gateway`, NGINX) |
| `auth-service` | Python 3.12, FastAPI | aucune | connexion, jetons, rôles : façade devant Keycloak ([guide](auth-service/README.md)) |
| `api-gateway` | Java 21, Spring Cloud Gateway | aucune | **ancienne** gateway, conservée pour le retour arrière (`docs/runbooks/gateway-rollback.md`) ; plus la porte d'entrée |
| `orders-service` | Java 21, Spring Boot | schéma `orders` | commandes, Saga (réserver, payer, compenser), idempotence, outbox |
| `stock-service` | Java 21, Spring Boot | schéma `inventory` | stock, entrepôts, réservations atomiques, exemplaires traçables |
| `payment-service` | Java 21, Spring Boot | schéma `payments` | paiement SIMULÉ, tentatives, nouvelle tentative explicite |
| `reloop-common` | Java (bibliothèque) | aucune | erreurs Problem, corrélation, sécurité JWT, idempotence, outbox |
| `catalog-service` | Python, FastAPI + GraphQL | MongoDB `reloop_catalog` | catalogue et CRUD GraphQL |
| `insights-service` | Python, FastAPI | schéma `analytics` | indicateurs temps réel et alertes (lus, alimentés par Spark) |
| `repairs-service` | Python, FastAPI | schéma `repairs` | demandes de réparation, correspondance expliquée, plan d'achats et prévision |

Structure d'un service Python : `app/` (main.py = routes, service.py = cas d'usage, security.py, config.py, clients.py), `db/migration/` (Flyway), `tests/unit/`, `Dockerfile`.
Structure d'un service Java : `src/main/java/.../` (Application, Controller, Service, Dto), `src/main/resources/` (application.yml, `db/migration/`).
Règles : un service ne lit jamais les tables d'un autre (il appelle son API) ; migrations Flyway jamais modifiées après application ; rôle SQL dédié.
Tableau complet des liens entre services : `docs/architecture/services-overview.md`.
