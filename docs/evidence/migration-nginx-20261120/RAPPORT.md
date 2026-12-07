# Rapport de migration, de recette et d'audit : gateway NGINX (2026-11-20)

> **Code examiné** : dépôt `reloop-market` du 2026-11-20, **après** la migration. Pas de Git dans ce dossier (`00-etat-initial.txt` : aucune branche ni commit) ; la version de travail est identifiée par les images exécutées (ci-dessous) et par la sauvegarde `reloop-market-AVANT-refonte-packages.zip` (avant la refonte des paquets, plus ancienne que la migration). Aucune modification n'est commitée ni publiée.
> **Statuts** : *vérifié* (commande exécutée, résultat conservé dans ce dossier), *adaptation justifiée*, *partiel*, *écart*, *non vérifié*.
> Décision : [ADR-013](../../adr/ADR-013-migration-gateway-nginx.md). Fonctionnement : [gateway.md](../../architecture/gateway.md). Avant/après : [gateway-avant-apres.md](../../architecture/gateway-avant-apres.md). Retour arrière : [gateway-rollback.md](../../runbooks/gateway-rollback.md).

## 1. Résultat en une page
| Critère de fin | Résultat |
|---|---|
| L'entrée publique utilise NGINX | **Vérifié** : `reloop-market-api-gateway-1` = `reloop-api-gateway:nginx-1.28.3` (NGINX 1.28.3, utilisateur `nginx`), seul port publié `127.0.0.1:18081` ; la gateway Spring n'est plus démarrée |
| Contrôle JWT | **Vérifié** : `auth_request` → `gateway-auth-service` ; absent, falsifié, ID token, expiré → 401 ; validateur arrêté → 503 `AUTH_UNAVAILABLE` (échec fermé) |
| Parcours et droits | **Vérifié** : 18 tests de l'ancienne gateway passent **sans modification** ; 21 tests NGINX ; 5 scénarios métier via NGINX ; recette A1–A10 : 231/231 contrôles |
| REST, GraphQL, chat | **Vérifié** (chat : `202` + sondage, aucun SSE ni WebSocket dans le projet) |
| Effets métier cohérents | **Vérifié** : commandes, paiement refusé + compensation, stock insuffisant, rejeu, concurrence (3 payées sur 8 demandes pour 3 pièces) |
| Métriques et traces reflètent la pile exécutée | **Vérifié** avec une réserve : durée par route seulement quand `OTEL_ENABLED=true` (spans) ; le validateur n'émet pas de span |
| Écarts résiduels | voir §9 : 1 test d'horloge (hôte/VM), 1 scénario navigateur sensible à l'heure (relancé seul : passe) |

## 2. Documents lus
Les documents pédagogiques (`Projet_final_Market (1).docx`, `Market (1).pptx`, `Market_decoupage_microservices.pptx`, fiche d'épreuve, grilles RNCP, maquette `market-dashboard-reactif.zip`) ont été lus **lors de la refonte du même jour** (voir [le rapport de refonte](../refonte-structure-20261120/RAPPORT.md) §1) ; ils n'ont **pas été relus** pour cette migration. Rappels : `Market (1)(3).pptx` n'existe pas sous ce nom (équivalent : `Market (1).pptx`) ; **les images des diapositives n'ont pas été examinées visuellement** (le schéma « nginx :8080 » vient du texte et des notes) ; la maquette à données simulées n'a servi que de référence d'écrans. Lus ou produits ici : `docs/architecture/inventaire-technologies.md`, rapport de refonte, README, contrats OpenAPI/GraphQL, fiches A1–A10, `compose.yaml`, ADR-005/012.

## 3. Phase A : audit initial (lecture seule) et références
- **Version de travail** : pas de Git ; images exécutées avant migration (`00-etat-initial.txt`) : `reloop-api-gateway:dev` (Spring Cloud Gateway Server WebMVC 5.0.2, Spring Boot 4.1.2, JRE Temurin 21.0.13) ; services Java/Python `…:dev` ; Keycloak 26.8.1 ; Kafka 4.3.2 ; Prometheus 3.15.1 ; Grafana 13.2.5 ; Tempo 2.10.10 ; collecteur OTel 0.164.0 ; Postgres 16.6 ; Mongo 7.0.16. Les composants du bilan transmis sont **confirmés** (manifestes, images, `docker ps`).
- **Fonctions de l'ancienne gateway** inventoriées avec fichier et lignes dans [gateway-avant-apres.md](../../architecture/gateway-avant-apres.md) (routes, réécritures, JWT, CORS, limitation, délais, en-têtes forgés, corrélation, santé, métriques ; aucune route vers Keycloak, les interfaces ou les outils d'exploitation).
- **Clients vérifiés** : applications (`EXPO_PUBLIC_API_URL`, 18081), assistant (`http://api-gateway:8080`), scripts ; les services Java et `repairs-service` s'appellent en direct, sans gateway.
- **Tests de référence avant migration** : `tests/integration/services/test_gateway.py` sur la gateway Spring : **18/18** (2 min 19 ; `01-baseline-test-gateway-spring.txt`).
- **Horloge** : écart VM Docker − hôte mesuré **+1,85 s** (`date` dans un conteneur) ; il explique l'échec connu du test d'expiration (§9, `08-diagnostic-horloge-expiration.txt`). Aucun refus de jeton n'a été attribué à la migration : le validateur tourne dans la VM, avec Keycloak, sur la même horloge.

## 4. Phase B : ce qui a été construit
| Livrable | Où |
|---|---|
| Configuration NGINX, image épinglée | `Backend/gateway/` (`Dockerfile` : `nginx:1.28.3-alpine-otel` ; `routes.conf`, `templates/`, `snippets/`) ; `nginx -V` : `http_auth_request_module`, `http_stub_status_module`, `ngx_otel_module` ; `nginx -t` OK |
| Validateur JWT interne | `Backend/services/gateway-auth-service/` (FastAPI + PyJWT, couches `routers/services/security/core/exceptions`) ; 23 tests unitaires |
| Compose, healthchecks, supervision | `compose.yaml:399-470` (`gateway-auth-service`, `api-gateway`, `api-gateway-spring` en profil `rollback`) ; `nginx-exporter` ; `prometheus.yml` ; `otel/collector.yaml` (spanmetrics) ; `gen_dashboards.py` (3 panneaux gateway, alerte 5xx étendue) |
| Table avant/après, procédure, ADR | `docs/architecture/gateway-avant-apres.md`, `docs/runbooks/gateway-rollback.md`, `docs/adr/ADR-013-…` |
| Tests | `tests/contract/test_gateway_config.py` (6), `tests/integration/services/test_nginx_gateway.py` (21), `test_recette_via_nginx.py` (5), `tests/integration/data/test_gateway_chain.py` (1), `scripts/gateway_accessibility.py` |

**Trouvailles de conception vérifiées à l'essai** (pas déduites de la documentation) :
1. `limit_req` s'exécute avant `auth_request` et **une seule fois par requête** : une limite par identité vérifiée n'est possible qu'après une redirection interne (`try_files` → `@routed`), toutes les zones `limit_req` doivent s'y trouver (`02-experience-limit-req-phase.md` ; première version : 400 appels sur 400 acceptés, détectée par le test hérité de la gateway Spring).
2. Le module `ngx_otel_module` refuse toute directive `otel_*` sans bloc `otel_exporter` : traces désactivées = aucune directive.
3. `WWW-Authenticate` est recopié automatiquement par `auth_request` : le reposer produisait un doublon (test : une seule occurrence).
4. Un test en-tête HTTP : la description d'erreur de `WWW-Authenticate` doit être ASCII (motif court `expired`, `signature`…), pas une phrase accentuée (échec détecté par les tests unitaires).
5. Les fichiers écrits par Python sous Windows reçoivent des fins de ligne CRLF : le script shell d'entrée du conteneur a échoué (« not found ») tant qu'il n'a pas été converti en LF.

## 5. Matrice d'accessibilité
**31/31 lignes conformes** ([07-matrice-accessibilite.md](07-matrice-accessibilite.md), `scripts/gateway_accessibility.py`) : front-office et back-office (HTTP 200), Keycloak (OIDC, JWKS RS256, jetons PKCE), NGINX (version, Server sans numéro), validateur (clés chargées), sondes des 7 services en direct **et** via NGINX (identité analyste), PostgreSQL, MongoDB (depuis `catalog-service`), Kafka (topics `reloop.*`), vue pipeline Spark/Delta via NGINX, MinIO, interface Spark, Prometheus (15 cibles, aucune hors service), métriques NGINX, Grafana, Tempo (recherche : traces racines `api-gateway`, `orders-service`, `inventory-service`, `payment-service`), spanmetrics, assistant (**local READY**, **Azure NOT_CONFIGURED : jamais déclaré testé**), Ollama (`llama3.2`, `qwen2.5`, `mistral`). Remarque : `/ready` de Tempo a répondu une fois 503 (démarrage), puis `ready` ; la preuve retenue est la recherche de traces.

## 6. Recette via NGINX : sécurité, métier, données, observabilité
### 6.1 Identités et contrôles d'accès (`test_gateway.py` 18, `test_nginx_gateway.py` 21)
| Contrôle | Résultat | Preuve |
|---|---|---|
| Jeton valide sur une action autorisée | 200/201 | tous les tests ; journal : `sub`, `roles`, `client` vérifiés |
| Absent, falsifié, `id_token`, illisible | 401 Problem `UNAUTHENTICATED`, un seul `WWW-Authenticate` (`realm` seul si absent ; `invalid_token` + motif sinon) | `test_rejections_carry_one_www_authenticate…` |
| **Expiré** | 401, `error_description="expired"`, motif `expired` au journal du validateur, **après** la tolérance de 5 s | `test_expired_token_is_refused…` (durée de vie imposée à 2 s) |
| Mauvais rôle REST / GraphQL | 403 `FORBIDDEN` décidé par le **service** (la gateway ne décide pas des rôles) | `test_the_validator_decides_identity_only…` ; GraphQL : alias à deux archivages → deux `FORBIDDEN` (client, analyste, ventes, logistique) |
| Client : ses dossiers vs ceux d'un autre | 404 sur la commande d'un autre | `test_order_flow_…_customer_isolation` ; recette Saga |
| Comptes techniques | autorisés sur `availability`, `orders` (lecture), `inventory`, santé ; **403** sur clients, entrepôts, tableau de bord, création de commande | `test_technical_account_passes_the_gateway_only_for_its_planned_operations` |
| Dépassement de débit | 429 + `Retry-After: 1` ; clé = `sub` (fausses `X-Forwarded-For` sans effet) ; autre utilisateur non limité ; rechargement ; **usage ordinaire jamais limité** (6 appels/s pendant 8 s) | `test_rate_limit_key_is_the_verified_identity…` ; seuils abaissés : [16-limitation-seuils-recette.txt](16-limitation-seuils-recette.txt) (6 acceptés puis 429 au 7ᵉ appel avec capacité 5) |
| Validateur indisponible | 503 `AUTH_UNAVAILABLE` + `Retry-After: 2` sur toute route protégée ; `readiness` = DOWN ; CORS préflight toujours servi ; reprise automatique | `test_validator_down_fails_closed…` |
| Journaux sans secret | ni jeton, ni signature, ni chaîne de requête dans NGINX ni dans le validateur | `test_authentication_failures_are_audited…`, `test_accepted_requests_log_…` |

### 6.2 Catalogue, 6.3 exemplaires, 6.4 commandes (`test_recette_via_nginx.py` 5/5, destination effective relue dans le journal NGINX)
- **Catalogue** : référence créée (`priceCents` entier, attributs variables conservés après `updateProduct`), version périmée → `CONFLICT`, SKU en double refusé, attribut obligatoire manquant → `VALIDATION_ERROR`, recherche plein texte par le moteur Strawberry, disponibilité remontée par **Stock** (4 pièces → `LOW`), produit commandé puis **archivé** (jamais supprimé : `deleteDraftProduct` refusé), route `catalog` → `:8004`. Schéma contractuel : `Backend/contracts/graphql/catalog.graphql` (conformité déjà vérifiée par `test_contract_conformance.py`, rejoué dans la passe d'intégration).
- **Exemplaires** : réception (série, produit, entrepôt, provenance), **en attente de contrôle : indisponible et non réservable (409)**, contrôle refusé : `REJECTED`, non réservable ; contrôle validé : disponible (grade) ; réservation puis libération ; historique exact `RECEIVED, QUALITY_CHECK, RESERVED, RELEASED`. **Limite constatée** : la réservation d'exemplaire est liée à un `repair_id`, **pas à une commande** : le lien commande ↔ exemplaire n'existe pas (hors périmètre actuel).
- **Commandes / Saga** : stock disponible + paiement accepté → `PAID`, réservation confirmée (6 en stock, 2 réservés) ; rejeu de la même clé → même commande sans seconde réservation ; même clé et autre corps → 409 ; paiement refusé (montant au-delà du plafond simulé) → `PAYMENT_FAILED`, Saga `COMPENSATED`, `STOCK_RELEASED`, stock rendu ; stock insuffisant → `CANCELLED`, Saga `FAILED` ; **concurrence** : 8 demandes pour 3 pièces → exactement 3 `PAID`, 5 `CANCELLED`, 3 réservées, aucune survente ; panne du service Stock : réponse contrôlée en moins de 30 s, autres routes disponibles, puis **reprise de la Saga** après redémarrage (commande menée à `PAID` une fois le disjoncteur refermé, quelques dizaines de secondes).
- **Non exerçable via NGINX par conception** : `X-Simulate-Payment` (simulation « résultat inconnu » / « délai ») est retiré par la gateway ; ces scénarios restent prouvés **en appel direct** (`test_unknown_payment_result…`, `test_payment_timeout…`, dans la passe d'intégration). Timeouts et circuit breaker du client métier : `test_inventory_outage_opens_the_circuit…` (passe d'intégration).

### 6.5 Réparations et A1–A10 (recette `scripts/acceptance_innovations.py`, [13-recette-A1-A10.txt](13-recette-A1-A10.txt))
**231/231 contrôles** : A1 45, A2 27, A3 21, A4 19, A5 24, A6 19, A7 4, A8 32, A9 29, A10 3, parcours transversal T 8. Appels publics via `GATEWAY_PORT` (NGINX). Fournisseur effectivement utilisé : **Llama local (Ollama `llama3.2`)** ; **Azure/Foundry NOT_CONFIGURED : jamais exécuté**. **gRPC** : absent (contrat `inventory.proto` proposé). **MCP** : absent. Les limites documentées des fiches (écarts de couverture des pièces complémentaires pour A5/outils de l'assistant/brouillon A9) sont celles du rapport de refonte ; cette passe confirme que A5 (plan multi-pièces, stock partagé sans double attribution), l'assistant (A6) et le brouillon A9 passent leurs contrôles ; A7 et A10 : présents (4 et 3 contrôles).

### 6.6 Kafka, Lakehouse, indicateurs : une action réelle suivie de bout en bout
[15-chaine-tracabilite.txt](15-chaine-tracabilite.txt) (`test_gateway_chain.py`) : une commande passée **via NGINX** avec `X-Correlation-Id` et `traceparent` fournis →
`corr=chain-22e9f15015` → journal NGINX (`request_id`, `trace_id` = identifiant W3C reçu) → trace Tempo `092eb1a7…` couvrant `api-gateway`, `orders-service`, `inventory-service`, `payment-service` → commande 379 → événement `02301de3-…` (le **corrélateur NGINX est dans l'événement curated**) → **Kafka `reloop.orders.events[2]@719`** relu dans le broker → même `(topic, partition, offset)` en zone **raw** → **curated** (Delta v1830) → API Indicateurs `orders_created` **504 → 505**. Chaque maillon est vérifié séparément ; **le validateur n'émet pas de span** (la sous-requête d'authentification n'est pas un span distinct).
Autres preuves (passe `data`, **31/31**, [11-data.txt](11-data.txt)) : zones raw / staging / curated / consumption, qualité (invalides en quarantaine, doublons, retards), alerte de stock ouverte puis résolue, pics de commandes et refus de paiement, arrêt brutal de Spark sans perte ni doublon, panne de Kafka rattrapée par le relais, compaction et voyage dans le temps Delta, réconciliation batch, observabilité (cibles, requêtes de tableaux de bord, alertes Grafana, trace à travers la gateway NGINX). Délais mesurés sur des identifiants propres à l'exécution (filtre sur `occurred_at`).

### 6.7 Observabilité de la gateway
Prometheus : cibles `gateway` (exporteur NGINX `:9113`, validateur `:8009`) et `span-metrics` (collecteur `:8889`) toutes `up` ; séries `nginx_connections_active`, `gwauth_decisions_total{outcome,reason}`, `traces_span_metrics_calls_total{service_name="api-gateway",span_name="GET orders",http_status_code}` ; tableau Grafana « Santé des services » : panneaux 8-10 + requêtes/s, p95, 5xx, 401/403/429 de la gateway ; alerte `reloop-http-5xx` étendue aux 5xx NGINX ; vérifié par `test_every_dashboard_query_is_valid_promql_and_key_series_exist`.
**Effet de la validation sur le temps de réponse** ([05-latence-nginx.json](05-latence-nginx.json), [05b-…](05b-latence-spring-retour-arriere.json)) : 300 appels séquentiels, p50 / p95 : direct 9,0 / 13,5 ms ; **NGINX + validateur 12,8 / 18,7 ms (≈ +3,7 ms)** ; ancienne gateway Spring 26,1 / 35,8 ms ; durée moyenne de validation **0,84 ms**.

## 7. Suites exécutées
| Suite | Commande | Résultat | Fichier |
|---|---|---|---|
| Référence avant migration | `pytest tests/integration/services/test_gateway.py` (gateway Spring) | 18/18 | `01-baseline-test-gateway-spring.txt` |
| Mêmes tests sur NGINX | idem | 18/18 | `03-test-gateway-existants-sur-nginx.txt` ; rejoués dans la passe finale ci-dessous |
| Statique, unitaire, contrat | `python scripts/run_tests.py --level static,unit,contract` | **10/10 étapes** : secrets, en-têtes, TypeScript ; unitaires dont validateur 23 ; contrat **38** (dont 6 de configuration NGINX) | `09-niveaux-rapides.txt` |
| Intégration complète | `python scripts/run_tests.py --level integration` | **553 réussis, 1 échec** (`test_access_token_actually_expires`, horloge, §9) en 24 min 39 ; une première passe interrompue par l'arrêt de Docker Desktop est conservée à part | `10-integration-complet.txt`, `10-…-interrompu-docker-arrete.txt` |
| Données | `python scripts/run_tests.py --level data` | **31/31** (14 min 11) | `11-data.txt` |
| Navigateur | `python scripts/run_tests.py --level e2e` | **139 réussis, 1 échec** (`admin-overview.spec.ts:197`, sensible à l'heure) ; **relance isolée : 1/1** | `12-e2e.txt`, `12b-e2e-relance-isolee.txt` |
| Recette A1–A10 | `python scripts/acceptance_innovations.py` | **231/231** | `13-recette-A1-A10.txt`, `docs/evidence/innovations-acceptance/` |
| Gateway NGINX, recette métier | `pytest test_gateway.py test_recette_via_nginx.py test_nginx_gateway.py` | **44/44** (passe finale, 5 min 42 ; ces deux derniers fichiers sont **postérieurs** à la passe d'intégration complète : ils ont été corrigés sur les écarts de leurs propres attentes — recherche plein texte, seuil `LOW`, reprise de la Saga — pas sur le code) | `14-nginx-gateway-et-recette-via-nginx.txt` |
| Chaîne de traçabilité | `pytest tests/integration/data/test_gateway_chain.py -s` | 1/1 | `15-chaine-tracabilite.txt` |
| JUnit (Java) | non rejoué : **aucun code Java modifié** ; dernier résultat 18/18 (refonte) | — | — |
Un scénario relancé seul est identifié comme tel (ligne navigateur). Aucune suite n'a été « corrigée » pour passer.

## 8. Audit final de conformité (lecture seule)
| Point | Consigne | Fichier et lignes | Vérification exécutée | Résultat | Conclusion |
|---|---|---|---|---|---|
| Gateway : produit | une API Gateway NGINX Open Source | `Backend/gateway/Dockerfile:5` (`FROM nginx:1.28.3-alpine-otel`), `compose.yaml:412-431` | `nginx -V`, `docker ps`, `test_the_active_public_entry_is_nginx…`, contrat (`auth_jwt` interdit) | NGINX 1.28.3 actif, sans module commercial, exécuté en `nginx` non privilégié | **Conforme et vérifié** |
| Gateway : routes | routage des services Spring et FastAPI | `routes.conf` (3 `map`) | `test_gateway_config.py` (tous les chemins OpenAPI), `test_every_public_route_reaches_its_service` (22 routes, destination effective) | 100 % du contrat routé ; `/v1/orders` et `/v1/orders/` ; `/v1/ordersX` → 404 ; `..%2f` → 404 | **Conforme et vérifié** |
| Gateway : JWT | contrôle d'authentification, module Open Source | `20-server.conf.template:48-62`, `auth-gate.conf`, `gateway-auth-service/app/security/tokens.py` | 23 unitaires + intégration (401/503) | `auth_request` ; signature, alg, exp, nbf, iss, aud, type ; JWKS borné ; échec fermé | **Conforme et vérifié** |
| Gateway : limitation | `limit_req`, 429, clé fiable | `20-server.conf.template:54,76-77`, `10-http.conf.template` | burst réel, seuils abaissés, `X-Forwarded-For` falsifié | clé = `sub` vérifié ; filets par IP et connexions | **Conforme et vérifié** (adaptation : `limit_req` après redirection interne, justifiée §4) |
| Gateway : timeouts, reprises, tailles | délais, aucune reprise d'écriture | `proxy.inc.template:31-37`, `20-server.conf.template:16` | arrêt et gel d'un service (503 / 504), 413 à 2 Mo, rejeu idempotent | 2 s / 10 s ; `proxy_next_upstream off` | **Conforme et vérifié** |
| Gateway : métriques | métriques reflétant NGINX | `prometheus.yml`, `collector.yaml`, `gen_dashboards.py` | cibles `up`, requêtes de tableau de bord | compteurs toujours ; **durée par route seulement avec traces** ; pas de span du validateur | **Partiel** |
| Gateway : résolution DNS, retour arrière | adresse changée, retour à Spring | `routes.conf`, `20-server.conf.template:23`, `compose.yaml:438` | adresse changée volontairement (test) ; bascule 21 s / 9 s | passe | **Conforme et vérifié** |
| Orchestration | Commandes appelle Catalogue, Stock, Paiement ; compensation ; extensions explicitées | `orders-service/.../clients/{CatalogueClient,InventoryClient,PaymentClient}.java`, `ResilientHttpClient.java` | Saga via NGINX (payée, refusée + compensée, stock insuffisant, concurrence, panne) ; passe d'intégration (circuit, résultat inconnu, délai) | passent ; **Réparations et Assistant** sont des extensions hors Saga (l'assistant appelle l'API avec le jeton de l'utilisateur) | **Conforme et vérifié** |
| Propriété des données | schémas et rôles PostgreSQL, privilèges, MongoDB | `docs/architecture/data-dictionary.md`, `Backend/database/` | `tests/integration/db` (dans la passe d'intégration verte) ; aucun SQL dans les services d'autrui (`test_layering.py`) | rôles par service, `PUBLIC` sans droits, liens `product_id` vérifiés par API, Mongo exclusif à `catalog_svc` | **Conforme et vérifié** |
| GraphQL | Strawberry, schéma, résolveurs, permissions, route | `catalog-service/app/graphql/{schema,permissions}.py`, `catalog.graphql` | `test_graphql_rights_are_evaluated_in_the_resolvers…`, catalogue via NGINX | `POST /v1/catalog/graphql`, alias et mutations refusés par rôle, 401 sans jeton | **Conforme et vérifié** |
| Kafka et Spark | événement réel suivi jusqu'à un indicateur ou une alerte | `Backend/data-platform/{outbox-relay,streaming}` | chaîne de bout en bout (§6.6), alerte ouverte/résolue, arrêt brutal | `orders_created` 504 → 505, offset retrouvé dans le broker | **Conforme et vérifié** |
| Lakehouse | quatre zones, transformations, catalogue, qualité, protection | `docs/architecture/data-platform.md`, `data-catalog.md` | passe `data` 31/31 ; **0 e-mail dans 19 066 lignes raw et 18 496 lignes curated** (`17-minimisation-emails.txt`) | zones, quarantaine, déduplication vérifiées | **Conforme et vérifié** pour les zones et la qualité ; **protection : adaptation justifiée** (voir ci-dessous) |
| Identité | correspondance Keycloak/Auth, rôles, accès | `Backend/infrastructure/keycloak/realm`, `authentication.md` | jetons réels pour 7 identités + compte de service, 403/404 par rôle et par objet | cohérent ; Keycloak sur son port (pas de préfixe), issuer inchangé | **Conforme et vérifié** |
| Structure | contrats, dossiers Java/Python, Dockerfile, démarrage Compose | `Backend/gateway/`, `Backend/services/gateway-auth-service/`, `compose.yaml` | `test_layering.py` (gateway-auth-service inclus), build et `up` Compose depuis images locales | conforme à ADR-012 ; **démarrage depuis une machine vierge non exécuté** | **Partiel** |
| gRPC, MCP, Azure/Foundry | statut fondé sur fichiers et exécutions | `Backend/contracts/proto/inventory/v1/inventory.proto` ; `assistant-service/app/clients/providers/foundry.py` | `GET /v1/assistant/status` | gRPC et MCP **absents** ; Azure **NOT_CONFIGURED** ; Llama local READY | **Écart** (fonctions prévues, non implémentées ; documenté) |

**Pseudonymisation vs minimisation** : la consigne pédagogique évoque la pseudonymisation des données personnelles du lac ; le projet a choisi la **minimisation à la source** (aucune adresse e-mail n'est émise dans les événements). Vérifié sur les données : **0 adresse dans 19 066 lignes raw et 18 496 lignes curated**. C'est une **adaptation justifiée** (la donnée n'existe pas, donc rien à pseudonymiser) mais elle ne démontre pas le mécanisme de pseudonymisation demandé ; l'accès restreint à la zone raw reste une politique écrite, non testée par un refus.

### Liens avec les compétences (grille RNCP) — socle demandé vs ajouts ReLoop
| Compétence | Preuves de cette migration | Statut |
|---|---|---|
| C1.1 base relationnelle | propriété des schémas, intégrité (réservation concurrente sans survente, compensation) | vérifié (socle) |
| C1.2 NoSQL | catalogue Mongo via GraphQL, index unique, attributs variables, archivage | vérifié (socle) |
| C1.3 lac | quatre zones, qualité, minimisation ; pseudonymisation remplacée | **partiel** |
| C1.4 scalabilité, disponibilité | timeouts, disjoncteur, panne et reprise ; **une seule instance NGINX/validateur** | **partiel** |
| C2.1 API | gateway NGINX, contrats, 401/403/429, droits par objet, GraphQL | vérifié (socle : routage, authentification, limitation ; ajouts ReLoop : corrélation, échec fermé, journal JSON, spans) |
| C2.2 streaming | chaîne événement → Kafka → Spark → indicateur ; arrêt brutal | vérifié |
| C2.3 transformation et intégration | zones, rejets, déduplication ; chaîne de bout en bout | vérifié |
| C2.4 optimisation, indicateurs | indicateurs affichés, latence mesurée, surcoût de la gateway mesuré ; compaction non remesurée | **partiel** |

## 9. Écarts résiduels, blocages et limites
1. **`test_access_token_actually_expires`** : échec reproductible (2 fois). Cause mesurée : la VM Docker est en avance sur Windows (+1,85 s par `date` ; à la fin d'un login de 4,6 s, `exp` dépasse encore l'heure de l'hôte de 5,3 s alors que la durée de vie est de 2 s) ; le test lit `exp` avec l'horloge de l'hôte (`08-diagnostic-horloge-expiration.txt`). Le même scénario passe par NGINX **réussit** (401 `expired`). Correctif d'environnement : `w32tm /resync` en administrateur, non appliqué.
2. **Scénario navigateur `admin-overview.spec.ts:197`** (fenêtre du tableau de bord, dépend de l'heure) : échec dans la passe complète, **passe en relance isolée** — comme lors de la refonte.
3. **Docker Desktop s'est arrêté** pendant une première passe d'intégration (arrêt du moteur, non lié au code) ; pile relancée, passe refaite en entier.
4. **Haute disponibilité** : une instance de NGINX et du validateur ; validateur indisponible ⇒ API coupée (par conception). Limitation non distribuée.
5. **Traces** : durée par route de la gateway = spans, donc `OTEL_ENABLED=true` ; le validateur n'émet pas de span ; `/ready` de Tempo a une fois répondu 503 au démarrage.
6. **gRPC, MCP absents ; Azure/Foundry jamais exécuté** (NOT_CONFIGURED) ; **pseudonymisation** non implémentée (minimisation) ; compaction Delta non remesurée ; CI GitHub écrite (nouvelle étape `nginx -t`) mais **jamais exécutée** ; démarrage depuis une machine vierge non exécuté ; dossier `.docx` et diaporama non régénérés ; **images des diapositives non examinées**.
7. Pas de TLS (développement), pas de SSE/WebSocket (inutilisés), pas de pool de connexions vers l'amont, routes modifiables par reconstruction de l'image.
8. Le lien **commande ↔ exemplaire** n'existe pas ; `X-Simulate-Payment` n'est pas utilisable via la gateway (par conception).

## 10. Commandes reproductibles
```powershell
docker compose --profile core --profile data --profile observability up -d --build
python scripts/run_tests.py --level static,unit,contract
.venv/Scripts/python -m pytest tests/integration/services/test_gateway.py tests/integration/services/test_nginx_gateway.py tests/integration/services/test_recette_via_nginx.py -q
.venv/Scripts/python -m pytest tests/integration/data/test_gateway_chain.py -q -s
python scripts/run_tests.py --level integration ; python scripts/run_tests.py --level data ; python scripts/run_tests.py --level e2e
.venv/Scripts/python scripts/acceptance_innovations.py
.venv/Scripts/python scripts/gateway_accessibility.py
docker compose --profile core stop api-gateway ; docker compose --profile core --profile rollback up -d --no-deps api-gateway-spring   # retour arrière
```
