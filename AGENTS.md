# AGENTS.md — ReLoop Market

Conventions pour tout contributeur, humain ou outil d'assistance au développement. Les consignes d'environnement et de sécurité (ne jamais afficher un secret, builds Java via Docker, `pip` derrière un proxy TLS) sont dans la section « Environnement et conventions techniques » du [README](README.md).

## Responsabilités
| Composant | Possède | Ne fait jamais |
|---|---|---|
| orders-service (Spring) | schéma `orders` ; Saga ; idempotence | lire `inventory`/`payments` en SQL ; faire confiance au montant du frontend ou à un `customer_id` fourni par un client |
| stock-service (Spring) | schéma `inventory` ; réservation atomique | exposer un 2ᵉ « disponible » stocké |
| payment-service (Spring) | schéma `payments` ; paiement **simulé** | stocker des données de carte |
| catalog-service (FastAPI) | MongoDB `reloop_catalog` (exclusif) ; GraphQL | stocker un stock faisant autorité |
| insights-service (FastAPI) | schéma `analytics` (alimenté par les pipelines) | lire les tables des autres services |
| Keycloak | identité, sessions, jetons | être doublé par une gestion de mots de passe maison |
| auth-service (FastAPI) | façade `/v1/auth/*` devant Keycloak (PKCE, refresh, déconnexion, profil) | recevoir un mot de passe ; détenir un secret de client ; émettre ou signer un jeton |
| api-gateway (NGINX Open Source, `gateway`) | routage `/v1/**`, limitation d'appels, CORS, corrélation, en-têtes d'identité forgés retirés | décider des rôles ou des droits sur un objet ; mettre `limit_req` dans la location d'`auth_request` ; reprendre automatiquement une écriture |
| gateway-auth-service (FastAPI) | validité du JWT (signature, exp, iss, aud) pour `auth_request` | autoriser une action ; accepter un jeton quand les clés JWKS sont injoignables |

## Règles de données (non négociables)
- Une base de données par rôle de service ; aucune FK ni jointure entre schémas ; `product_id`/`order_id` = liens vérifiés par le code via API.
- Dates `TIMESTAMPTZ` en UTC ; montants `BIGINT` en centimes + devise ; quantités entières contrôlées par CHECK.
- Migrations dans le service propriétaire, **jamais modifiées après application** : Flyway pour Java (ajouter `V<n+1>`), Alembic pour les services
  Python (`alembic/versions`, ajouter une révision et mettre `app/models` à jour). Pas de `ddl-auto`.
- Le bootstrap SQL ne crée que bases/rôles/schémas/privilèges, jamais de tables.
- Aucun secret dans Git ; secrets via `.env` généré (`python scripts/setup.py`). Les services n'utilisent jamais le superuser.
- Les données de démonstration sont synthétiques et marquées (`is_synthetic` / `synthetic: true`). Aucun KPI écrit à la main.
- Les scripts destructifs sont séparés (`scripts/reset_dev.py --yes-destroy-dev-data`).

## Commandes
```bash
python scripts/setup.py && docker compose --profile core up -d      # bases + migrations
.venv/Scripts/python Backend/data/database/seeds/seed.py                         # seeds (relançable)
.venv/Scripts/python -m pytest tests/integration/db tests/contract -q   # bases + contrats
(cd Backend/services/catalog-service && ../../../.venv/Scripts/python -m pytest -q)  # unitaires catalog-service
.venv/Scripts/python -m pytest tests/integration/auth -q                  # Keycloak réel + catalog-service (~3 min)
.venv/Scripts/python -m pytest tests/integration/services -q              # services Java réels : droits, Saga, concurrence, pannes (~5 min)
.venv/Scripts/python -m pytest tests/integration/data -q                  # pipeline Kafka/Spark/Delta, insights, observabilité (~15 min ; profils core + data + observability)
(cd Backend/services/insights-service && ../../../.venv/Scripts/python -m pytest -q)  # unitaires insights-service
(cd Backend/services/repairs-service && ../../../.venv/Scripts/python -m pytest -q)   # unitaires repairs-service (barème de correspondance, droits)
(cd Backend/services/assistant-service && ../../../.venv/Scripts/python -m pytest tests/unit -q)   # unitaires assistant-service (sans réseau ni modèle)
(cd Backend/services/gateway-auth-service && ../../../.venv/Scripts/python -m pytest -q)   # unitaires du validateur JWT de la gateway
(cd Backend/services/auth-service && ../../../.venv/Scripts/python -m pytest -q)   # unitaires de la façade de connexion
.venv/Scripts/python scripts/auth_demo.py                              # parcours de connexion complet (n'affiche aucun jeton)
.venv/Scripts/python -m pytest tests/contract/test_gateway_config.py -q   # routes NGINX vs contrat OpenAPI, règles de sécurité de la configuration
.venv/Scripts/python -m pytest tests/integration/services/test_gateway.py tests/integration/services/test_nginx_gateway.py tests/integration/services/test_recette_via_nginx.py -q   # gateway NGINX réelle
.venv/Scripts/python scripts/gateway_accessibility.py      # matrice d'accessibilité de tous les composants (un appel représentatif chacun)
.venv/Scripts/python scripts/maven_test.py                          # JUnit des services Java (Maven dans Docker : le JDK local est 17, le projet exige 21)
.venv/Scripts/python -m pytest tests/integration/repairs -q                  # exemplaires + réparations sur les services réels (profil core)
.venv/Scripts/python scripts/keycloak_reimport.py --yes                   # ré-importe le realm (dev uniquement)
.venv/Scripts/python scripts/backup_restore_check.py                # sauvegarde + restauration isolée
.venv/Scripts/python scripts/gen_data_dictionary.py                 # régénère le dictionnaire
.venv/Scripts/python scripts/gen_env_examples.py                    # un .env.example par service (après tout changement de compose)
git hook run pre-commit                                             # le contrôle exécuté à chaque commit (ci/)
.venv/Scripts/python scripts/k8s.py up && .venv/Scripts/python -m pytest tests/k8s -v   # registre de services Kubernetes (puis : k8s.py down)
```

## Critères de vérification
- Une fonctionnalité n'est « terminée » que si une commande l'exerce sur de vrais moteurs et que la preuve est citée
  (`docs/evidence/`, sortie de test). Un fichier qui porte son nom ne suffit pas.
- Les mocks ne prouvent pas la fiabilité transactionnelle : tester la réservation concurrente sur PostgreSQL réel.
- Mettre à jour `docs/progress.md` (réalisé / vérifié / non exécuté / bloqué / prochaine action) et `docs/requirements-matrix.md` à chaque incrément.
- Ne jamais prétendre avoir exécuté une vérification non réalisée ; indiquer le blocage et la commande reproductible.

## Interfaces
- Packages partagés : `design-tokens`, `shared-types` (GÉNÉRÉS depuis l'OpenAPI : `npm run gen:types`), `api-client`, `ui`. Pas d'entités de service partagées.
- Jamais de secret dans `EXPO_PUBLIC_*`. Jetons web en mémoire seulement. Un écran sans traitement derrière = « Indisponible », jamais de chiffres inventés.
- Tests : `npm test -w @reloop/design-tokens -w @reloop/api-client` ; `npm run typecheck` ; `npm run e2e` (Playwright, lit `.env` lui-même ; projets `customer` 8081 et `admin` 8082, applications à exporter avant : `npm run export:web -w @reloop/customer -w @reloop/admin`).

## Interdits
Effectuer un paiement réel, écrire à de vrais fournisseurs ou à de vraies adresses (les e-mails de démonstration vont au serveur de capture), publier un secret, une clé ou une donnée personnelle, modifier la configuration globale de l'outil de développement d'un contributeur.
