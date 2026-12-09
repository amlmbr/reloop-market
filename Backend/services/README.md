# Backend/services/ : microservices (un propriétaire par donnée)

Tous les services sont ici, **y compris les services innovants** (`repairs-service`, `assistant-service`), comme dans l'arborescence du cours.

| Service | Techno | Données | Rôle |
|---|---|---|---|
| `gateway-auth-service` | Python 3.12, FastAPI, PyJWT | aucune | valide le JWT pour `auth_request` de NGINX (la passerelle publique est `../Backend/gateway`, NGINX) |
| `auth-service` | Python 3.12, FastAPI | aucune | connexion, jetons, rôles : façade devant Keycloak ([guide](auth-service/README.md)) |
| `orders-service` | Java 21, Spring Boot | schéma `orders` | commandes, Saga (réserver, payer, compenser), annulation, ticket de livraison, idempotence, outbox |
| `stock-service` | Java 21, Spring Boot | schéma `inventory` | stock, entrepôts, réservations atomiques, exemplaires traçables (**A2**) |
| `payment-service` | Java 21, Spring Boot | schéma `payments` | paiement et remboursement SIMULÉS, tentatives, nouvelle tentative explicite |
| `reloop-common` | Java (bibliothèque) | aucune | erreurs Problem, corrélation, sécurité JWT, idempotence, outbox |
| `catalog-service` | Python, FastAPI + GraphQL | MongoDB `reloop_catalog` | catalogue et CRUD GraphQL |
| `insights-service` | Python, FastAPI | schéma `analytics` | indicateurs temps réel et alertes (lus, alimentés par Spark) |
| `repairs-service` | Python 3.12, FastAPI | schéma `repairs` | **innovation** : **A1** demandes de réparation · **A3** rapprochement expliqué · **A4** recommandations · **A5** plan d'achats · **A8** prévision |
| `assistant-service` | Python 3.12, FastAPI, Ollama | schéma `assistant` | **innovation** : **A6** assistant (outils, sources, droits, RAG, secours Llama) · **A9** brouillons d'achat approuvables |

Les fiches A1 à A10 (besoin, statut réel, preuves, limites) sont dans [`docs/innovations/`](../../docs/innovations/README.md). **A7 et A10 sont prévus, non développés.** Azure Foundry (A6) n'a jamais été exécuté.

Structure d'un service Python : `app/` (`main.py`, `routers/`, `schemas/`, `services/`, `clients/`, `repositories/`, `models/`, `security/`, `core/`, `exceptions/`), `alembic/` ou `db/migration/`, `tests/`, `requirements.txt`, `Dockerfile`, `.env.example`.
Structure d'un service Java : `src/main/java/.../` (`controller/`, `dto/`, `service/`, `client/`, `repository/`, `entity/`, `mapper/`, `security/`, `config/`, `exception/`), `src/main/resources/` (`application.yml`, `db/migration/`), `src/test/java/`.
Règles : un service ne lit jamais les tables d'un autre (il appelle son API) ; migrations jamais modifiées après application ; rôle SQL dédié.
Tests d'un service seul : `cd Backend/services/repairs-service && ../../../.venv/Scripts/python -m pytest -q`. Liens entre services : `docs/architecture/services-overview.md`.
