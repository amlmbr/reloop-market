# tests/ : pyramide de tests

Tous les niveaux se lancent avec **`python scripts/run_tests.py --level <niveau>`** (voir `--help`). Les marqueurs pytest sont posés automatiquement d'après le dossier.

| Niveau | Où | Ce qu'il prouve | Prérequis | Durée indicative |
|---|---|---|---|---|
| **static** | `scripts/secret_scan.py`, `check_headers.py`, `npm run typecheck` | aucun secret, code commenté, types cohérents | aucun | ~40 s |
| **unit** | `Backend/services/*/tests/unit/`, `Frontend/packages/*/src/*.test.ts`, `Frontend/apps/admin/src/*.test.ts` | logique pure : barème de correspondance, sac à dos, prévision, droits, contraste, calculs du tableau de bord | aucun | ~15 s |
| **java** | `Backend/services/*/src/test/java` (JUnit 5, Maven dans l'image Temurin 21 : `python scripts/maven_test.py`) | fonctions pures des services Java : erreurs Problem, empreinte d'idempotence, journal d'audit des refus 403, jeton-seau de l'ancienne gateway Spring (retour arrière), assemblage des objets d'API | Docker (aucun service) | ~1 min |
| **contract** | `tests/contract/` | OpenAPI valide, sécurité et rôles déclarés partout, routes versionnées, **table de routage NGINX = chemins du contrat** (`test_gateway_config.py`) | aucun | ~7 s |
| **integration** | `tests/integration/{db,auth,services,repairs}/` | bases, droits, Saga, concurrence, pannes, réparations, recommandations sur services et bases RÉELS ; **gateway NGINX** : `Backend/services/test_gateway.py`, `test_nginx_gateway.py`, `test_recette_via_nginx.py` | `python scripts/up.py` | ~20 min |
| **data** | `tests/integration/data/` | Kafka, Spark, Delta, déduplication, reprise après arrêt brutal, alertes, observabilité | `python scripts/up.py --all` | ~15 min |
| **e2e** | `tests/e2e/` | parcours navigateur (Chromium) boutique et back-office, droits, responsive de 360 à 1440 px | stack + `npm run export:web` | ~12 min |

Sélection fine : `pytest tests -m "integration and repairs"`, `-m "not data"`, etc. Les tests e2e se lancent par `npm run test -w @reloop/e2e` (`-g` pour filtrer).
Règles : les mocks ne prouvent pas la fiabilité transactionnelle (réservation concurrente testée sur PostgreSQL réel) ; les données de test sont isolées (`RL-TST-*`) et purgées ;
une fonctionnalité n'est « vérifiée » que si une commande l'exerce et que la preuve est dans `docs/evidence/`.

## Vue d'ensemble
La pyramide va du plus rapide au plus réaliste : **statique** (secrets, en-têtes, types), **unitaires** (fonctions pures de chaque service, JavaScript), **contrats** (OpenAPI, GraphQL, passerelle, événements), **intégration** sur la **vraie pile** (Keycloak, PostgreSQL, services réels), **données** (Kafka, Spark, Delta, observabilité, pannes), **navigateur** (Playwright : parcours réels client et back-office), **réplicas** (plusieurs instances, scénario Black Friday). Un **verrou d'exécution** et des identités de test (`RL-TST-<exécution>`) empêchent deux suites de se gêner et de polluer les données de démonstration. Les suites récentes : réparateurs partenaires (intégration et navigateur), restauration d'un produit, communications entre services, suivi de livraison par phases.

## Isolation des exécutions (verrou, identité, propriété des données)

Les niveaux **integration**, **data** et **e2e** partagent UNE pile réelle. Règles appliquées par le code (`tests/run_guard.py`, ADR-020), pas par la discipline :

| Règle | Mise en œuvre |
|---|---|
| **Une exécution à la fois** | verrou exclusif `.test-run/lock.json`, pris par `scripts/run_tests.py` (niveaux integration/data/e2e), par pytest dès qu'un test d'intégration est sélectionné et par Playwright (`global-setup.ts`). Une seconde exécution est **refusée** (code 3) avec le nom du détenteur. Un verrou dont le processus est mort est repris, l'exécution est marquée « abandonnée ». |
| **Séquentiel** | le lanceur exécute les niveaux dans l'ordre `static, unit, java, contract, integration, data, e2e`, jamais en parallèle ; Playwright reste à `workers: 1`. Lancer deux commandes à la main en même temps est refusé par le verrou. |
| **Chaque exécution a une identité** | `R<6 hex>`, transmise aux sous-processus (`RELOOP_TEST_RUN_ID` + jeton d'héritage). Les produits de test se nomment `RL-TST-<identité>-<groupe>-<hasard>` (`run_guard.new_sku`, `e2eSku` côté Playwright). |
| **Une exécution ne supprime que ce qu'elle possède** | produits de SON identité (et ceux d'une exécution ABANDONNÉE prouvée par le registre) puis leurs dépendances ; pour les tables sans lien produit (clients de test, réparations, clés d'idempotence, outbox) : seulement les lignes créées depuis le début de l'exécution (horloge de la base). |
| **Résidus anciens** | jamais supprimés automatiquement. `python scripts/test_residue.py` les liste ; `--purge-legacy --yes` les retire (exécution inactive exigée). |

Limite connue : la plage d'identifiants produit `990000–990999` reste réservée aux tests (produits PostgreSQL sans fiche catalogue) ; les données du schéma `assistant` (conversations, rapports, réceptions) ne sont pas purgées (elles appartiennent à l'utilisateur de test, pas aux tables métier).

## Suites ajoutées le 2026-12-18
`tests/e2e/specs/customer-experience.spec.ts`, `admin-experience.spec.ts`, `customer-tracking.spec.ts` (parcours visiteur, langues, inscription, profil, rôles, suivi) ; `tests/integration/services/test_account_and_public_catalog.py`, `test_emails_and_tracking.py`, `test_monthly_revenue_api.py` ; `tests/integration/data/test_lake_hardening.py`, `test_minio_identities.py` ; `tests/replicas/test_black_friday.py` (plusieurs instances). Outils : `scripts/health_check.py` (tout est up ?), `scripts/assistant_smoke.py`, `scripts/lake_backup_restore.py`, `scripts/lake_remediation_report.py`.
