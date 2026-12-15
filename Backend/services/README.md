# Backend/services/ : microservices (un propriétaire par donnée)

Tous les services sont ici, **y compris les services innovants** (`repairs-service`, `assistant-service`), comme dans l'arborescence du cours.

| Service (README) | Techno | Données | Rôle |
|---|---|---|---|
| [`gateway-auth-service`](gateway-auth-service/README.md) | Python 3.12, FastAPI, PyJWT | aucune | valide le JWT pour `auth_request` de NGINX (la passerelle publique est `Backend/gateway`, NGINX) |
| [`auth-service`](auth-service/README.md) | Python 3.12, FastAPI | aucune | connexion, jetons, rôles : façade devant Keycloak |
| [`orders-service`](orders-service/README.md) | Java 21, Spring Boot | schéma `orders` | commandes, saga (réserver, payer, compenser), annulation, **livraisons et livreurs**, idempotence, outbox |
| [`stock-service`](stock-service/README.md) | Java 21, Spring Boot | schéma `inventory` | stock, entrepôts (capacité, saturation), réservations atomiques, exemplaires traçables (**A2**), gRPC |
| [`payment-service`](payment-service/README.md) | Java 21, Spring Boot | schéma `payments` | paiement et remboursement **simulés ou Stripe en mode test** (aucun paiement réel) |
| [`reloop-common`](reloop-common/README.md) | Java (bibliothèque) | aucune (entités `OutboxEvent` et `IdempotencyKey` mappées sur les tables de chaque schéma) | erreurs Problem, corrélation, sécurité JWT, idempotence, outbox |
| [`catalog-service`](catalog-service/README.md) | Python, FastAPI + GraphQL | MongoDB `reloop_catalog` | catalogue et CRUD GraphQL |
| [`insights-service`](insights-service/README.md) | Python, FastAPI + worker | schéma `analytics` | indicateurs, **centre d'alertes**, abonnements et e-mails d'équipe, **rapport hebdomadaire** |
| [`repairs-service`](repairs-service/README.md) | Python 3.12, FastAPI | schéma `repairs` | **innovation** : **A1** demandes de réparation (besoin par pièce) · **A3** rapprochement expliqué · **A4** recommandations · **A5** plan d'achats · **A8** prévision |
| [`assistant-service`](assistant-service/README.md) | Python 3.12, FastAPI, Ollama | schéma `assistant` | **innovation** : **A6** assistants interne et client (outils, sources, droits, RAG, secours Llama) · **A9** brouillons d'achat approuvables |

Composants de données (README dans chaque dossier de `Backend/data/`) : [`airflow`](../data/airflow/README.md), [`streaming`](../data/streaming/README.md), [`flink-alerts`](../data/flink-alerts/README.md), [`outbox-relay`](../data/outbox-relay/README.md), [`minio`](../data/minio/README.md), [`event-generator`](../data/event-generator/README.md), [`catalog`](../data/catalog/README.md) ; supervision : [`observability`](../observability/README.md).

Les fiches A1 à A10 (besoin, statut réel, preuves, limites) sont dans [`docs/innovations/`](../../docs/innovations/README.md). **A7 et A10 sont prévus, non développés.** Azure Foundry (A6) n'a jamais été exécuté.

Structure d'un service Python : `app/` (`main.py`, `routers/`, `schemas/`, `services/`, `clients/`, `repositories/`, `models/`, `security/`, `core/`, `exceptions/`), `alembic/` ou `db/migration/`, `tests/`, `requirements.txt`, `Dockerfile`, `.env.example`.
Structure d'un service Java (Spring Data JPA + Lombok, [ADR-040](../../docs/adr/ADR-040-couches-jpa-et-lombok.md), [détail](../../docs/architecture/structure-java-jpa.md)) : `src/main/java/.../` (`controller/`, `dto/`, `service/` = interface + `…Impl`, `client/`, `repository/` = `JpaRepository`, `entity/` = `@Entity`, `mapper/`, `security/`, `config/`, `exception/` — seulement ceux qui contiennent du code), `src/main/resources/` (`application.yml`, `db/migration/`), `src/test/java/`.
Règles : un service ne lit jamais les tables d'un autre (il appelle son API) ; migrations jamais modifiées après application ; rôle SQL dédié.
Tests d'un service seul : `cd Backend/services/repairs-service && ../../../.venv/Scripts/python -m pytest -q`. Liens entre services : `docs/architecture/services-overview.md`.
