# ADR-022 — Noms de dossiers du cours, un Dockerfile par service, Alembic, contrôle à chaque commit

Date : 2026-12-07 · Statut : accepté et appliqué

## Contexte
Un contrôle du dépôt face aux supports de cours a relevé des écarts de forme : `inventory-service`, paquets `repo`, `sec` et noms au pluriel,
un seul Dockerfile pour les services Java, un seul `.env.example`, aucun `models/` ni `alembic/` côté Python, pas de dépôt git.

## Décisions
| Sujet | Décision |
|---|---|
| Nom du service | `stock-service`, paquet `com.reloop.stock` |
| Paquets Java | `controller`, `service`, `repository`, `security`, `client`, `exception`, `event`, `mapper` |
| Docker | un Dockerfile par module Java (contexte commun `Backend/services`) |
| Configuration | un `.env.example` par service, **généré** depuis compose et le code, sans secret |
| Python | migrations **Alembic** et modèles SQLAlchemy dans `app/models` pour repairs, assistant, insights |
| CI | dépôt git local ; hook `ci/hooks/pre-commit` ; le workflow GitHub est conservé |

## Ce qui ne change pas, volontairement
- Chemins publics `/v1/inventory*`, schéma SQL `inventory`, rôles `inventory_*`, paquet protobuf `reloop.inventory.v1` : les renommer casserait
  des contrats et des données pour un gain nul. Les migrations Flyway déjà appliquées ne sont pas modifiées.
- Les dépôts Python gardent leur SQL explicite : les modèles SQLAlchemy décrivent les tables (et un test les compare à la base réelle), ils ne
  servent pas à écrire.
- Le catalogue (MongoDB) n'a ni `models/` ORM ni Alembic : son schéma est un validateur MongoDB.
- Pas de gestion de mots de passe maison : Keycloak tient l'identité ([ADR-keycloak-identity](ADR-keycloak-identity.md)). Un `auth-service` a ensuite été
  demandé par l'utilisateur le 2026-12-07 : il n'est qu'une façade devant Keycloak ([ADR-025](ADR-025-auth-service-facade.md)).

## Conséquences
Une base déjà migrée par Flyway côté Python est reprise telle quelle : chaque révision Alembic se contente de noter une version déjà appliquée.
Preuves : `tests/integration/db/test_python_models.py`, `tests/contract/test_env_examples.py`, `tests/contract/test_layering.py`.
