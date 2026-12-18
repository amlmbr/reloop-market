# Progression ReLoop Market

## Incrément 0 — inspection, outils, décisions (2026-11-03)

**Réalisé** : lecture de `Projet_final_Market.docx` (texte + 3 schémas intégrés) et `Market.pptx` (13 diapositives) ; inventaire des outils ;
matrice d'exigences ; ADR initiaux.

**Constats** (à connaître) :
- Les pièces jointes n'étaient **pas** dans le dossier de travail (dossiers vides, un `sujet/readme.md` de 6 lignes). Elles ont été retrouvées dans
  Téléchargements : `Projet_final_Market (1).docx` et `Market (1).pptx`, **supposés être les bons documents** (noms et contenu cohérents avec la commande).
  Les « trois captures » sont les 3 schémas intégrés au `.docx` ; trois fichiers `Capture d'écran 2025-05-19 …png` du même dossier n'ont **pas** été utilisés.
- Outils : Docker Desktop (démarré manuellement, ~3 min), Python 3.12, Node 24, Git ; **JDK 17 seulement** (Java 21 requis) ; pas de `psql`, `mongosh`, `pandoc`.
- `pip` bloqué par un certificat d'intermédiaire TLS : contourné proprement (`--cert`, magasin Windows exporté), pas de `--trusted-host`.
- `sujet/readme.md` mentionne « nginx » comme gateway ; la commande impose Spring Cloud Gateway (ADR-005).

## Incrément 1 — bases de données (terminé)

**Réalisé et vérifié** (preuves : `docs/evidence/`, sortie de `pytest`) :
- PostgreSQL 16.6 : base `reloop` (schémas `orders`, `inventory`, `payments`) et base `keycloak` dédiée ; 7 rôles non privilégiés (propriétaire + exécution par service, `keycloak`) ;
  PUBLIC sans droits ; `search_path` par rôle ; DELETE accordé seulement sur `idempotency_keys`/`outbox_events`.
- Migrations Flyway V1 (3 services) appliquées **depuis une base vide**, rejeu « up to date » ; contraintes : CHECK quantités/montants, FK internes, transitions de statut,
  capacité d'entrepôt, un paiement réussi maximum, une réservation vivante par commande ; partitionnement mensuel de `inventory.stock_movements` (élagage vérifié).
- MongoDB 7.0.16 authentifié : validateur par catégorie (16 refus testés), 7 index, compteur `product_id` atomique (200 incréments concurrents, 0 doublon),
  deux utilisateurs (`catalog_owner`, `catalog_svc` limité).
- Seeds déterministes et **relançables** : 30 produits (2 brouillons, 1 archivé), 20 clients, 3 entrepôts, 70 commandes (statuts DELIVERED/SHIPPED/PREPARING/PAYMENT_FAILED/CANCELLED),
  61 paiements dont 2 reprises explicites, 366 mouvements, 566 événements d'outbox non publiés. Cohérences testées (totaux, stock = Σ mouvements, réservé = réservations vivantes,
  paiements ↔ statuts, `product_id` PG ↔ Mongo). Entrepôts : LYO 62 %, LIL 93,3 % (saturation), MRS 38 % ; 5 références faibles.
- Concurrence : dernière pièce réservée par deux transactions → un seul succès (mise à jour conditionnelle) ; la requête naïve est arrêtée par le CHECK.
- `pytest tests/integration/db` : **107 passés** (reconstruction depuis zéro incluse : `docs/evidence/db-from-scratch-20261103T102421Z.txt`).
- Sauvegarde/restauration dans des cibles jetables `--network none` : 31 tables aux empreintes identiques, privilèges et validateur Mongo conservés
  (`docs/evidence/backup-restore-20261103T101922Z.md`).
- EXPLAIN avant/après (`docs/evidence/explain-demo-20261103T102038Z.md`) : requête indexée 9,55 → 0,31 ms ; mois seul 10,4 → 2,0 ms (300 000 lignes, cette machine) ; Mongo 50 000 → 9 411 documents examinés.
- Livrables : dictionnaire généré, diagrammes Mermaid, ADR-001/002/003/004/005, runbook, contrat d'enveloppe d'événement (3 tests de conformité).

**Implémenté mais non exécuté** : `.github/workflows/ci.yml` (non écrit) ; diagrammes Mermaid (syntaxe non rendue/validée par un moteur).

**Non vérifié / limites** :
- Les rôles de test utilisent des mots de passe locaux aléatoires ; aucun test d'intégration avec Keycloak (non démarré).
- Les tests de charge/performance ne sont pas faits ; aucun chiffre de débit n'est avancé.
- Pas de dépôt Git initialisé : l'absence de secrets versionnés repose sur `.gitignore` et la structure, pas sur un scan d'historique.
- La transaction « commande entière ou rien » et la Saga sont des **structures de données prêtes**, pas de la logique exécutée.

**Bloqué / à décider** :
- Java 21 absent en local (JDK 17) : décider entre image Maven/Temurin 21 dans Docker (recommandé) et installation d'un JDK 21.
- Versions Spring Boot / Spring Cloud / Keycloak / Expo / Spark / Delta : à vérifier sur les pages officielles au début de chaque incrément (voir `versions.md`).

**Prochaine action** : incrément 2 — contrats (OpenAPI, GraphQL SDL, schémas d'événements) puis Keycloak (realm, clients, rôles) et `catalog-service` (GraphQL, premier service exécutable contre MongoDB), ensuite orders/inventory/payment (Saga, idempotence, outbox) et gateway.

## Incrément 2 — identité, contrats, services métier, Saga et gateway (TERMINÉ sauf insights-service)

Preuve : `docs/evidence/increment2c-tests-*.txt` — **345 tests passés, 0 échec** : 114 (bases + contrats), 29 (catalog unitaire), 76 (Keycloak + catalog, jetons réels), 126 (inventory / payment / orders / gateway / conformité du contrat, conteneurs Java réels).

**Réalisé et vérifié**
- **Keycloak 26.8.1** : realm importable, 3 clients publics PKCE S256 + 1 confidentiel, 7 rôles, rotation des refresh tokens, déconnexion, compte de service limité, persistance au redémarrage (voir `docs/runbooks/keycloak.md`).
- **catalog-service** (FastAPI + GraphQL) : JWT/JWKS, droits par opération, vue client restreinte, `product_id` atomique, version optimiste, archivage/suppression avec échec fermé.
- **Services Java 21 / Spring Boot 4.1.2** (Maven multi-modules, wrapper, build dans Docker) : `reloop-common` (Resource Server OIDC RS256 + iss + aud + exp + type Bearer, erreurs `application/problem+json` avec `correlation_id`, idempotence, outbox), `inventory-service`, `payment-service`, `orders-service`.
  - **inventory** : réservation atomique (verrou de ligne + UPDATE conditionnel + CHECK), confirmation, libération sans double effet, consommation à l'expédition, réception avec capacité d'entrepôt, expiration par balayeur (testée avec échéance réelle), mouvements et événements dans la même transaction.
  - **payment** (simulé) : succès, refus, résultat inconnu, réponse perdue ; jamais de double paiement ; nouvelle tentative explicite après refus ; aucune donnée de carte.
  - **orders** : Saga persistante (ADR-006), idempotence (rejeu, conflit 409, requêtes concurrentes), total serveur, contrôle d'objet client A ≠ client B, transitions logistiques, clients commerciaux, diagnostic.
  - **Résilience** : timeouts, bulkhead, circuit breaker (ouverture observée), retry limité aux opérations idempotentes ; panne du stock puis reprise, y compris après redémarrage d'orders-service.
- **api-gateway** (Spring Cloud Gateway Server WebMVC, `docs/architecture/gateway.md`) : validation du jeton à l'entrée, routage vers 4 services, en-têtes d'identité forgés retirés, limitation d'appels par utilisateur (429 + `Retry-After`), délais bornés vers l'amont (504 en ~2 s pour un service arrêté, ~11 s pour un service gelé), corrélation ; parité des 20 opérations du contrat avec les services directs.
- **Autorisation par route dans la chaîne de filtres** (avant la validation du corps) + `@PreAuthorize` en défense en profondeur.
- **Contrats** : OpenAPI 3.1 (22 opérations, 20 `x-implemented: true` conformes aux services en marche), SDL GraphQL, enveloppe d'événement.

**Défauts trouvés par les tests et corrigés** (pour la soutenance) : gateway sans délai (un service gelé bloquait > 60 s ; les propriétés `http-client.*` sans effet, fabrique fournie explicitement) ; corps 401 en ISO-8859-1 ; 500 sous requêtes concurrentes de même clé (saga exécutée deux fois, corrigé par verrou optimiste + reprise conditionnée au bail) ;
**422 au lieu de 403 pour un rôle non autorisé** (la sécurité de méthode s'exécutait après la validation du corps) ; 500 sur paramètre obligatoire absent et sur méthode non autorisée ; contrat GraphQL divergent du service ; access token sans `sub` / avec email.

**Constats**
- Keycloak : cookies de session `Secure` ⇒ connexion OK sur `localhost`, pas en HTTP sur IP LAN (téléphone/émulateur : HTTPS local nécessaire, non exécuté).
- Les services Java n'ont pas de tests unitaires JUnit : leur vérification repose sur les tests boîte noire contre les conteneurs réels (choix assumé, voir `docs/runbooks/services.md`).

**Non implémenté**
- `insights-service` (dashboard, alertes), relais Kafka de l'outbox, métriques Prometheus/Grafana/OpenTelemetry. Limitation d'appels de la gateway **en mémoire** (une seule instance) : Redis non implémenté.
- Vérification « référence déjà commandée » du catalogue auprès d'orders-service (la suppression d'un brouillon reste refusée), création de stock automatique à la création d'un produit.
- Tests de charge ; test multi-instances du réconciliateur ; remboursement d'un paiement réussi dont la réservation est perdue.

**Bloqué / à décider** : HTTPS local pour Keycloak (mobile).

**Prochaine action** : incrément 3 (design tokens, applications `customer` et `admin`) ou incrément 4 (Kafka, Spark, lakehouse) — l'ordre du cahier des charges est l'incrément 3, mais l'incrément 4 débloque les indicateurs réels du back-office.

## Incrément 3 — interfaces (web TERMINÉ : front-office et back-office ; mobile natif écrit, non exécuté)

Preuves : `docs/evidence/e2e-all-*.txt` (**47 scénarios Playwright passés : 26 client + 21 back-office**, Chromium, applications exportées, gateway + services + Keycloak + PostgreSQL réels) ;
`docs/evidence/regression-part1-*.txt` (114 bases + contrats, 29 catalog unitaires, 16 + 9 JS, typecheck) ; `docs/evidence/regression-part2-*.txt` (76 Keycloak réel + 156 services Java réels, 0 échec ; total **447** : 375 serveur, 25 JS, 47 navigateur) ; `docs/evidence/secret-scan-*.txt`.

**Réalisé et vérifié**
- **Monorepo npm** : Expo SDK 58.0.22 / React Native 0.88.1 / React 19.3.0 / Reanimated 4.7.1 / expo-router 58 / TanStack Query 5 / TypeScript 6.0.3 (versions lues sur docs.expo.dev et fixées par `expo install`).
- **Paquets** : `design-tokens` (palette sobre, accent teal, statuts fg+bg, **16 contrastes WCAG AA testés**), `shared-types` (**types générés depuis l'OpenAPI**), `api-client` (jeton Bearer, `ApiError` typée avec `correlation_id`, `NetworkError` ≠ refus, 401 sans boucle, clé d'idempotence obligatoire, aucun prix envoyé ; 9 tests), `ui` (boutons, cartes, badges, squelettes, états vide/erreur/indisponible, formats € et Europe/Paris), **`auth`** (OIDC PKCE partagé par les deux applications, extrait du front-office : les 26 scénarios client repassent après le refactor).
- **Front-office client** (`Frontend/apps/customer`) : accueil, catalogue (recherche, catégories, tri, pagination), fiche produit (compatibilité validée/non validée, disponibilité issue de l'API stock), panier, commande (**Idempotency-Key stable, résultat inconnu annoncé, relance sans doublon**), suivi, compte. « Demandes de réparation » : **« Indisponible »**.
- **Back-office web** (`Frontend/apps/admin`, 21 scénarios) :
  - *Accès* : porte de connexion sans aucun appel métier ; un compte client est refusé (« Accès refusé », aucun appel) ; menus et actions par rôle vérifiés pour analyste, commercial, responsable catalogue, logistique, administrateur ; déconnexion sans restauration silencieuse ; navigation clavier.
  - *Vue d'ensemble* : nombre de commandes recoupé avec une lecture directe du service ; CA payé, panier moyen, taux de rupture, références faibles, alertes de saturation calculés depuis les API ; alertes temps réel **« Indisponible »**.
  - *Commandes* : filtre statut / tri / pagination **exécutés par l'API** (requêtes observées) ; cycle Payée → En préparation → Expédiée → Livrée par le rôle logistique avec historique ; le commercial voit la Saga sans pouvoir avancer la commande ; création par le commercial pour un client (total serveur 100,00 € pour 2 × 50,00 €) ; erreur 503 avec identifiant de corrélation et « Réessayer ».
  - *Catalogue* : formulaire dynamique par catégorie (erreurs de saisie locales puis création, modification avec version 2, archivage d'un produit publié) ; lecture seule pour les autres rôles.
  - *Logistique* : taux d'entrepôt identique à l'API ; réception de stock (validation locale, rejet serveur d'une quantité hors capacité, puis mouvement `+4` visible) ; filtre « sous le seuil » exécuté par l'API.
  - *Observabilité* : santé réelle des 4 services via la gateway, disjoncteurs et Sagas ouvertes (admin) ; latence, erreurs, lag Kafka, traces/Grafana **« Indisponible »**. Réglages : session et rôles. Réparations / Approvisionnements / Assistant : **« Indisponible »**.
- **Côté serveur ajouté pour les interfaces** : `GET /v1/availability`, `GET /v1/inventory/movements`, relais authentifié des santés `/v1/health/*`, **CORS explicite** (origines 8081/8082, jamais `*`).
- **Accessibilité / responsive** (front-office) : focus clavier visible, Entrée, réduction des animations, 3 tailles d'écran sans défilement horizontal.

**Défauts trouvés par les tests / l'observation, corrigés** : accès au panier après ajout ; `router.push` empilant un second navigateur d'onglets ; libellé d'onglet tronqué ; `Retry-After` invisible sans CORS exposé ; intitulé Keycloak illisible ; **écran blanc du back-office après connexion** (`Link asChild` de expo-router transmettait un style en tableau au DOM → remplacé par un `Pressable` avec navigation du routeur, Entrée gérée au clavier) ; `createOrder` du client d'API ne pouvait pas viser un client commercial (paramètre `customer_id` ajouté) ; test « stock sous le seuil » trop large (le compteur contenait « physique »).

**Écart backend découvert (non corrigé)** : le service catalogue **refuse toute suppression de brouillon** dans l'environnement Docker, car sa vérification « référence déjà commandée » n'est reliée à aucun service (échec fermé, voulu par la conception mais jamais branché). L'écran affiche ce refus réel ; le test le vérifie. À corriger : endpoint interne d'orders-service + jeton technique (backlog).

**Constats** : les écrans Expo Router restent montés mais masqués (identifiants de test en double : tests cadrés par écran) ; le harnais a **refusé** que je lise le mot de passe de test pour le saisir dans le navigateur intégré → la connexion est **vérifiée par des tests Playwright qui lisent `.env` eux-mêmes**, pas par une saisie manuelle dans le navigateur du poste ; aucune capture d'écran du back-office n'a été regardée en détail (seule une capture d'échec l'a été) : contraste et mise en page petit écran du back-office **non vérifiés visuellement**.

**Implémenté mais non exécuté** : application **mobile native** (navigateur système, schéma `reloopcustomer://`, refresh token dans `expo-secure-store`) — aucun émulateur ni appareil ; HTTPS local nécessaire (cookies Keycloak `Secure`).

**Non implémenté** : mode sombre, lecteur d'écran réel, création d'un client commercial depuis l'écran de commande, administration des utilisateurs dans l'application, extensions réparations/approvisionnements/assistant (écrans « Indisponible »).

**Prochaine action** : incrément 4 — `insights-service`, relais Kafka de l'outbox, Spark/MinIO/Delta, Prometheus/Grafana/OpenTelemetry : ils remplaceront les indicateurs calculés côté client et les blocs « Indisponible » de la vue d'ensemble et de l'observabilité.

## Incrément 4 — données temps réel, observabilité (TERMINÉ ; limites ci-dessous)

Preuves : `docs/evidence/increment4-regression-*.txt` (premier passage avec échecs, puis relances), `docs/evidence/increment4-e2e-*.txt` (**49 scénarios Playwright passés**).
Totaux : **512 tests** = 438 serveur (124 bases + contrats, 29 catalog, 17 insights, 76 Keycloak, 164 services Java, 28 plateforme de données) + 25 JS + 49 navigateur.
**Honnêteté sur la preuve** : la suite des 28 tests de données n'a pas été rejouée d'un seul tenant après la dernière correction (27 réussis + 1 corrigé relancé seul) ; un scénario e2e client a échoué une fois sans être reproduit.

**Réalisé et vérifié (pile Docker réelle)**
- **Kafka 4.3.2 (KRaft)**, 3 topics × 3 partitions ; **relais d'outbox** (rôle d'exécution de chaque service) en at-least-once ; panne de Kafka : commandes acceptées, événements publiés une seule fois au retour.
- **Spark 4.0.5 + Delta 4.0.1 sur MinIO** (4 zones raw / staging / curated / consumption) : validation avec **quarantaine motivée**, **déduplication par `event_id`**, fenêtres d'1 min avec **watermark 10 min**, stock reconstitué depuis les deltas (**égal au stock d'inventory** pour les 30 références du jeu de démonstration), alertes `LOW_STOCK` / `ORDER_SPIKE` / `PAYMENT_FAILURE`. Garantie : at-least-once + écritures idempotentes = effet exactly-once (ADR-007).
- **Reprise sur checkpoint** : `docker kill` du pipeline pendant l'arrivée d'événements → comptes exacts, ni perte ni doublon. **Batch de réconciliation** : 196 commandes recomptées contre 187 en streaming ; les 9 manquantes sont des événements tardifs écartés par le watermark (0 écart inexpliqué). **Catalogue de données** généré (lignage, schémas, versions, voyage dans le temps) : `docs/architecture/data-catalog.md`.
- **Générateur synthétique** (doublons, tardifs, invalides, pics, refus, stock bas) qui annonce le décompte attendu ; les tests comparent ce décompte au contenu réel des tables.
- **Schéma `analytics`** (PostgreSQL, 3 rôles à droits minimaux, testés) et **insights-service** (FastAPI : synthèse, série horaire, alertes, état du pipeline) via la gateway ; le contrat OpenAPI est désormais entièrement implémenté (22 opérations).
- **Back-office** : alertes en direct (un événement publié dans Kafka apparaît à l'écran puis disparaît après réapprovisionnement), fraîcheur du pipeline, page Observabilité (5 services, 4 requêtes du pipeline, liens Grafana).
- **Observabilité** : Prometheus (12 cibles), Grafana (2 tableaux de bord + 5 règles d'alerte provisionnés), traces OpenTelemetry → Tempo (**une trace unique gateway → orders → inventory → payment**), alerte « service hors service » déclenchée puis résolue en arrêtant payment-service.

**Défauts trouvés par les tests / l'observation, corrigés** : topics Kafka perdus à la recréation du conteneur (l'image écrit dans `/tmp` : `KAFKA_LOG_DIRS`) ; courtier annoncé en `localhost` (IPv6 d'abord sous Windows) ; `batch_id` INT vs BIGINT dans Delta ; **signe de vie du pipeline périmé sans trafic** (l'âge du dernier lot faisait croire à une panne : listener Spark + `heartbeat_at`) ; répertoire de l'agent OTel sans droit de traversée pour l'utilisateur non privilégié ; YAML du contrat cassé par un `: ` non protégé ; jeton du compte de service (5 min) expirant pendant la suite des services ; test « chemin non routé » devenu faux quand `/v1/dashboard` a été routé ; interférence entre deux tests partageant une minute d'agrégation.

**Écarts et limites (à connaître)**
- **MinIO : aucune image officielle n'est plus distribuée** (Docker Hub, Quay) ; compilé depuis les sources à `RELEASE.2025-10-15`, **non maintenu en amont** (ADR-008).
- Un seul courtier Kafka en PLAINTEXT, Spark en mode local, **aucun test de charge** ; alertes Grafana **sans canal de notification** ; catalogue (Python) non tracé ; ports de métriques joignables en local.
- Le jeu de démonstration initial est compté « en retard » (ingéré longtemps après son `occurred_at`) ; les tests des services injectent des commandes réelles dans le pipeline : `scripts/reset_data_platform.py --yes` remet l'analytique d'équerre.
- `WAREHOUSE_SATURATION` n'est pas calculée par le pipeline (capacité absente des événements) ; le seuil de stock bas du pipeline (≤ 5) est global, distinct du seuil par ligne d'inventory.
- Les tests de la plateforme de données et des services Java exigent les profils `core` + `data` (+ `observability` pour les traces) : la suite complète dure environ 40 minutes.
- **Incident** : une recherche a affiché par erreur une ligne de `.env` (mot de passe PostgreSQL local de Keycloak) dans cette conversation ; secret local de développement, mais à régénérer (`python scripts/setup.py --force` puis `python scripts/reset_dev.py`) avant tout partage de ce journal.
- Aucune capture d'écran de Grafana ni de la nouvelle page Observabilité n'a été examinée visuellement.

**Prochaine action** : incrément 5 — extensions V1 (`repairs-service`, traçabilité des unités, correspondance automatique expliquée), puis 6 (CI, dossier, soutenance).

## Incrément 5 — réparations, exemplaires traçables, correspondance expliquée (TERMINÉ ; limites ci-dessous)

Preuves : `docs/evidence/increment5-regression-*.txt`. Totaux : **610 tests** = 527 serveur (143 bases + contrats, 29 catalog, 17 insights, 14 repairs, 76 Keycloak, 196 services Java dont 83 de conformité du contrat,
23 exemplaires + réparations, 29 plateforme de données) + 25 JS + 58 navigateur. **Honnêteté sur la preuve** : 3 scénarios e2e ont échoué au passage complet (défauts de test, corrigés) et n'ont été relancés qu'isolément.

**Réalisé et vérifié (services réels, vrai Keycloak, vrai catalogue)**
- **Exemplaires physiques** (`inventory.units`, `quality_checks`, `unit_events`) : cycle `PENDING_QC → IN_STOCK → RESERVED → INSTALLED | REJECTED`, **stock compté à la certification**, historique et contrôles **immuables** pour les services (droits SQL testés),
  réservation = réservation ordinaire (`repair_id` XOR `order_id`) avec **déclencheur de libération** (annulation, expiration par le balayeur) ; 8 réservations concurrentes d'un exemplaire → un seul gagnant.
- **`repairs-service`** (FastAPI, schéma `repairs`, rôles propres, compte de service Keycloak dédié) : demandes idempotentes, **correspondance déterministe EXPLIQUÉE** (barème 70/40 + 10 + 20/10/0, somme des points = score, motifs d'exclusion), modèles d'équipement issus du catalogue (aucune correspondance approchante),
  **validation utilisateur avant toute réservation** (la correspondance ne réserve rien : testé API et navigateur), refus, relance, annulation (l'exemplaire est rendu), clôture (installation tracée sur l'équipement), **course entre deux clients** (un gagnant, l'autre « indisponible » sans réservation fantôme),
  réconciliation d'une réservation perdue, **panne de l'inventaire** (503 + `Retry-After`, nouvelle tentative de même clé sans double réservation), droits objet par objet (404 pour la demande d'un autre client).
- **Interfaces** : écran client (modèle, panne, catégorie, budget ; propositions avec critères, avertissements et pièces écartées ; acceptation, refus, annulation en deux temps) ; back-office : page Réparations (décider pour le client, clôturer, lecture seule pour l'analyste) et section Logistique → Exemplaires (réception, contrôle PASS+grade / FAIL, historique).
- **Événements** `unit.*` et `repair.*` ajoutés au contrat, au relais, à Kafka (`reloop.repairs.events`) et à la validation Spark : les 8 types traversent outbox → Kafka → curated sans quarantaine.
- **Contrat** : 16 nouvelles opérations (`/v1/inventory/units*`, `/v1/repairs*`), types régénérés, conformité vérifiée sur les services directs ET via la gateway.

**Défauts trouvés par les tests / l'observation, corrigés** : après une nouvelle recherche, les anciennes propositions « indisponibles » restaient affichées (tour précédent désormais « remplacé ») ; le nettoyage des données de test ignorait exemplaires et réparations ; jeton de compte de service expirant en cours de suite ; nombre de migrations attendu par schéma ; ordre des gestionnaires de contexte dans un test SQL ; score attendu faux dans un test navigateur (le barème était juste) ; produits d'essai repoussant un produit hors de la première page.

**Incidents d'environnement (à connaître)** : Docker Desktop ne redémarrait plus (socket périmé `dockerInference`, boîte d'erreur proposant « Reset to factory defaults » qui a reçu une action sans intervention de ma part : volumes et images vérifiés **intacts** ; contournement : renommer `%LOCALAPPDATA%\Docker\run`) ; le build Docker de `repairs-service` échouait en `CERTIFICATE_VERIFY_FAILED` (interception TLS) : support optionnel `corporate-ca.pem` ajouté.

**Limites** : une commande (Saga) ne désigne pas d'exemplaire (ADR-010) ; aucune notification au client ; l'acteur enregistré est l'identifiant Keycloak (le jeton d'accès ne porte pas le nom de connexion) ; aucune capture d'écran des nouveaux écrans n'a été regardée.

**Prochaine action** : incrément 6 (CI, dossier, soutenance) ; en parallèle, refonte visuelle des interfaces (tableaux de bord, illustrations) et images de bases de démonstration, demandées après l'incrément 5.

## Après l'incrément 5 — images de bases, refonte visuelle, documentation de lancement
- **Images Docker de démonstration** (`Backend/database/demo/`, `scripts/build_demo_images.py`) : PostgreSQL 16 et MongoDB 7 avec les données déjà dedans (70 commandes, 20 clients, 59 lignes de stock, 3 entrepôts, 61 paiements, 366 mouvements ; 30 produits Mongo), construites depuis les scripts du projet, exportées en `reloop-demo-images.tar.gz` (422 Mo). Vérifié : base lisible avec le mot de passe public de démonstration, authentification imposée. Mot de passe **public** (`reloop_demo`) : jamais pour autre chose. Non publié (aucun registre).
- **Documentation** : `docs/architecture/services-overview.md` (tableaux : Backend/services/technologies/ports, plateforme de données, appels entre services, flux d'événements, propriété des données, rôles, arborescence) et `docs/runbooks/quickstart.md`. Les dossiers n'ont **pas été déplacés** : un déplacement casserait compose, tests et chemins ; la structure est documentée telle qu'elle est.
- **Interfaces** : tableau de bord du back-office (indicateurs avec variation, courbe commandes/chiffre d'affaires, répartition, entonnoir, carte de chaleur, stock, pipeline), illustrations SVG générées (héros, catégories, produits), cartes animées au survol. Inspiration : motifs publics uniquement, pas de copie, pas de rétro-ingénierie de dépôt (voir `docs/design/references.md`).
- **Vérifié après la refonte** : `tsc` propre, 33 tests JS (design-tokens 16, api-client 9, admin 8), exports web des deux applications, **suite navigateur complète : 59 réussis / 0 échec** (`docs/evidence/increment5-ui-e2e-20261104T100128Z.txt`). **Non revérifié** : les suites serveur (527) n'ont pas été relancées après cette refonte (aucun code serveur modifié) ; aucun mode sombre ; pas de vraies photos.

## Complément design : responsive, animations, thème Keycloak (2026-11-06)
Détail : [design/responsive-and-motion.md](design/responsive-and-motion.md) ; références et REA : [design/reference-analysis.md](design/reference-analysis.md) ; captures réelles : `docs/design/captures/` (5 largeurs × boutique et back-office, Keycloak 390 et 1440).
- **Fait et vérifié (navigateur Chromium, pile Docker réelle)** : nouveaux tokens (27 tests de contraste), coque responsive partagée (barre latérale / rail / barre inférieure / tiroir), favoris locaux, grille et filtres adaptatifs, galerie, barre d'achat fixe, chronologie de commande, back-office sur la même coque, thème Keycloak.
  **Suite navigateur complète : 84 réussis / 0 échec** (`docs/evidence/design-responsive-e2e-final-20261106T104053Z.txt`), dont les nouveaux fichiers `customer-responsive` et `admin-responsive` (largeurs 360, 390, 768, 1024, 1440 ; tiroir, focus, Échap, barre inférieure, redimensionnement, réduction des animations).
  Après ce run : un défaut de contenu rogné sur téléphone (cartes du back-office) a été trouvé **à la lecture d'une capture**, corrigé (`maxWidth: 100 %`), et un test de contenu rogné ajouté ; ce test et les tests de débordement ont été relancés (10 scénarios) : réussis, sauf un interrompu par une mise en veille du poste puis relancé et réussi. Les autres scénarios n'ont **pas** été rejoués une seconde fois après ce dernier correctif CSS.
- **REA** : non utilisé (Node local v24.9.0 < 24.22.1 requis ; l'installation modifie la configuration globale de l'agent). Aucune analyse REA n'a été réalisée. Références consultées : 3 pages de documentation publique (dont 1 dont le contenu n'a pas pu être extrait).
- **Non fait / non vérifié** : Android et iOS (aucun émulateur ; retour Android, zones sûres, clavier mobile non vérifiés) ; lecteur d'écran réel ; favoris côté serveur ; coordonnées et livraison du checkout (le service de commandes n'accepte pas d'adresse) ; `ResponsiveDataList` et `CartLine` non extraits ; thème Keycloak en anglais ; Firefox et Safari non testés.
- **Bases locales de l'utilisateur** : `scripts/load_local_databases.py` — base MongoDB `reloop_market` **créée** dans le MongoDB local (30 produits, 7 index ; `ProduitsDB` intacte, 156 documents). Base PostgreSQL locale : **non faite** (mot de passe du serveur local requis).

## Incrément 6 — CI, dossier, soutenance, aide à la décision, structuration (2026-11-06)
Audit complet de la fiche projet : [audit-fiche-projet.md](audit-fiche-projet.md).
- **Fait et vérifié** : plan d'achats sous budget (A5) et prévision de la demande (A8) dans repairs-service, écran « Approvisionnements » (38 tests unitaires Python au total dans repairs-service, 8 tests d'intégration ajoutés, 3 scénarios navigateur) ; **correspondance automatique** (surveillance 30 s, test d'intégration) et carte sur la vue d'ensemble ; contrat OpenAPI à 44 opérations (types régénérés) ; `scripts/run_tests.py` (niveaux static, unit, contract, integration, data, e2e), marqueurs pytest posés par dossier, `scripts/secret_scan.py` (23 secrets du `.env` recherchés : aucun trouvé), `scripts/check_headers.py` (189 fichiers commentés) ; READMEs de dossier ; 66 en-têtes de code ajoutés.
  Régression : parcours navigateur **87 scénarios** (`docs/evidence/inc6-e2e-final-20261106T141726Z.txt` : 86 réussis, 1 échec = test fragile sur un message qui disparaît après 8 s ; test corrigé puis relancé deux fois : réussi ; l'ensemble n'a pas été rejoué d'un seul tenant après cette correction) ; groupe d'intégration `repairs` : 31 réussis (5 min 59 s) ; niveaux rapides : 8/8.
- **Écrit, non exécuté dans son environnement cible** : `.github/workflows/ci.yml` (jamais exécuté sur GitHub : aucun dépôt distant) ; `scripts/up.py` (testé sur la pile construite, **jamais depuis une machine vierge** ; une reconstruction forcée a échoué sur la construction de MinIO derrière un proxy TLS d'entreprise : la reconstruction est donc devenue optionnelle `--rebuild`).
- **Dossier technique** : `docs/dossier/Dossier_technique_ReLoop_Market.docx`, **22 pages** (mesurées avec Word) ; **soutenance** : [soutenance/plan-et-demonstration.md](soutenance/plan-et-demonstration.md) et [questions-jury.md](soutenance/questions-jury.md). **Non répétée.** Le champ « Équipe » est à renseigner.
- **Non fait** : assistant interne, extraction de fiches techniques, agent d'achats, fine-tuning ; événements de navigation ; compléments de la demande de réparation (quantité, urgence, date, états acceptés) ; alerte de saturation par le pipeline ; essais Android/iOS.
- **Bases locales de l'utilisateur** : nouvelle base `reloop_market` créée dans MongoDB et PostgreSQL 17 locaux (sans toucher aux autres bases) : `scripts/load_local_databases.py`.

## Innovations A1–A10 : assistant, secours local, actions d'interface, recommandations (2026-11-06)
Détail et preuves : [../innovations/README.md](../innovations/README.md) · matrice : [../innovations/MATRICE_EXIGENCES_PREUVES.md](../innovations/MATRICE_EXIGENCES_PREUVES.md) · ADR : [adr/ADR-011-assistant-et-recommandations.md](adr/ADR-011-assistant-et-recommandations.md).
- **Fait et vérifié (pile Docker réelle, Keycloak, passerelle, PostgreSQL, vrai Llama `llama3.2:latest`)** : `assistant-service` (migration, rôles, routes de passerelle, 401/403) ; chat asynchrone avec outils, sources et étapes ; secours local ; bascule « Azure injoignable » (point d'accès volontairement fermé) sans rejouer d'action ; actions d'interface avec ledger et accusé ; brouillons d'achat approuvables (A9) ; recommandations de pièces V1 (A4) ; interface de chat, liens profonds (commandes, réparations, catalogue, approvisionnements), rail « Pour votre atelier ».
- **Tests** : assistant-service 97 unitaires ; repairs-service 64 unitaires (dont 18 A4, 8 multi-pièces) ; JS back-office 8 supplémentaires (table d'actions, périodes Paris→UTC) ; intégration assistant 17 + recommandations 8 ; contrat 6 ; suite navigateur **admin 45/45** (`docs/evidence/assistant-e2e-admin-20261106.txt`) et **client 48/48** (`docs/evidence/assistant-e2e-customer-20261106.txt`) ; intégration assistant + réparations **56 réussis, 0 ignoré** (`docs/evidence/assistant-integration-20261106T180156Z.txt`) ; niveaux statique, unitaire et contrat : 9/9 étapes vertes (`docs/evidence/assistant-tests-static+unit+contract-20261106T175924Z.txt`).
- **Évaluations** : `scripts/eval_assistant.py` (comportement du vrai modèle local : 9 cas sur 10 conformes, l'échec = demande ambiguë) ; A4 hors ligne synthétique ; bascule Azure injoignable : `docs/innovations/A6-assistant-interne/evidence/`.
- **Défauts trouvés par les tests réels et corrigés** : message d'espaces accepté ; identifiant de tâche non-UUID refusé par la base (création d'un brouillon par l'API) ; corpus absent de l'image Docker ; état « Azure prêt » affiché alors que seulement configuré ; petit modèle qui écrit l'appel d'outil en texte (écarté puis re-demande sans outil) ; **outil d'écriture appelé sans demande** après correction (garde d'intention + outils retirés au tour de correction) ; PATCH absent du CORS de la passerelle ; rail « Pour votre atelier » non recalculé après une nouvelle demande (cache) ; collision de modules `conftest` entre dossiers d'intégration.
- **Bloqué** : Azure / Microsoft Foundry — aucun accès fourni : aucun appel réel, aucun déploiement, aucun agent publié ; état `NOT_CONFIGURED`. Runbook et définition prêts (`docs/innovations/A6-assistant-interne/foundry/`).
- **Non fait** : A7 (extraction), A10 (fine-tuning), A4 V2 collaborative et collecte d'événements, streaming, embeddings, WAPE/MASE (A8).
- **Limites à connaître** : le petit modèle local est non déterministe (mesures dans `docs/innovations/A6-assistant-interne/evaluation.md`) ; l'évaluation A4 est synthétique ; la conversation affichée est perdue au rechargement de page (le serveur la garde 30 jours).

## A5 multi-pièces branché (2026-11-07)
- **Fait et vérifié** : migration `V2__additional_parts.sql` (contraintes en base), saisie `additional_categories` (API + application client), détail du dossier (client et back-office), `plan_purchases_multipart` et `GET /v1/repairs/recommendations/purchases?parts=multi` (défaut inchangé), bascule dans « Approvisionnements ». Un dossier à plusieurs pièces n'est compté que si toutes sont couvertes ; stock partagé sans double attribution. Tests : 19 unitaires, 12 d'intégration (pile réelle), 2 e2e navigateur ; dictionnaire de données régénéré.
- **Limites** : correspondance/réservation (A3) et brouillons d'achat (A9) restent limités à la pièce principale ; coûts estimés (aucune offre fournisseur).
- **Incident d'environnement** : Docker Desktop ne démarrait pas (socket périmé `dockerInference`) ; correctif habituel appliqué (dossier `run` renommé en `run.stale-20261107`). Un `docker compose up --build` n'a pas reconstruit l'image `repairs-service` : vérifier le code dans le conteneur (`docker compose exec repairs-service grep …`) avant de tester.

## Refonte de « Mes réparations » (client), 2026-11-07
Détail : [design/repairs-redesign.md](design/repairs-redesign.md) · captures : `docs/evidence/repairs-redesign/` (données e2e) et `docs/evidence/repairs-redesign-demo/` (modèles de démonstration).
- **Fait et vérifié (Chromium, pile Docker réelle, Keycloak)** : formulaire en trois étapes (Équipement, Pièces, Détails), palette locale ivoire/jade, récapitulatif à droite (bureau) ou feuille repliable (téléphone), puces supprimables, limite de trois, « Peu importe », erreur serveur ramenée au champ, état de chargement lié à `POST /v1/repairs`, résultats en deux blocs (recherche de la pièce principale / plan d'achats A5, couverture « Indisponible » côté client). Aucun changement serveur ni de contrat.
- **Tests** : 9 tests unitaires purs (`Frontend/apps/customer/src/repairs/rules.test.ts`, dont 11 paires de contraste) ; `tsc` propre (client et back-office) ; **suite navigateur du projet client : 61 réussis / 0 échec** (`docs/evidence/repairs-redesign-customer-e2e-20261107.txt`), dont 12 scénarios nouveaux (`customer-repairs-wizard.spec.ts` : dossier simple, dossier multi-pièces, règles, conservation de la saisie, refus 422, service indisponible, chargement, clavier/ARIA, réduction des animations, téléphone 390 px, burger) et les scénarios de `customer-repairs.spec.ts` adaptés au parcours en étapes.
- **Défauts trouvés par les tests et corrigés** : react-native-web 0.21 ignore `accessibilityState` (états ARIA ajoutés via `aria-*`) ; Espace/Entrée n'activaient pas les cartes `radio`/`checkbox` (gestion explicite) ; le focus d'étape pouvait être repris par le bouton « Continuer » (nouvelles tentatives bornées, sans voler un focus déplacé par l'utilisateur) ; anneau de focus affiché après un simple clic (désormais clavier seulement) ; bouton de feuille violet dans une page jade (prop `accent` ajoutée à `AccessibleDialog`, optionnelle).
- **Non vérifié** : Android/iOS (le collage du bas de page est `position: sticky`, web seulement ; `KeyboardAvoidingView` écrit, jamais essayé), clavier à l'écran d'un vrai téléphone, lecteur d'écran réel, Firefox/Safari. La suite navigateur du **back-office n'a pas été relancée** : seul `Frontend/packages/ui/src/dialog.tsx` (prop optionnelle) est partagé ; `tsc` du back-office est propre.
- **Hors périmètre, inchangé** : extensions multi-pièces d'A3, de la réservation et d'A9 ; barre latérale et coque (violettes) ; cartes de propositions du détail.

## Direction ivoire / jade : coque partagée, vue d'ensemble de l'atelier, détail d'un dossier (2026-11-07)
Détail : [design/jade-shell-and-overview.md](design/jade-shell-and-overview.md) · captures : `docs/evidence/jade-shell/`.
- **Fait et vérifié (Chromium, pile Docker réelle, Keycloak)** : jetons jade (ivoire, jade, menthe) et composants partagés (`Button`, `Card`, champs, `ProposalCard`) ; coque jade foncé (groupes, indicateur menthe qui glisse, rail réduit avec infobulles au survol et au focus, menu du compte, tiroir et barre inférieure) pour le client **et** le back-office ; vue d'ensemble recomposée (indicateurs, graphique à côté de « À traiter », derniers dossiers) branchée sur les API commandes, stock, entrepôts et réparations ; période qui agit sur les blocs concernés, fraîcheur affichée, trois états distincts (zéro / période sans données / indisponible), liens vers les vues filtrées (commandes, logistique, réparations) ; cartes de proposition avec volet « Pourquoi cette pièce ? » ; libellé « Géré par l'atelier » sur les pièces complémentaires ; réservation envoyée une seule fois (double clic réel : une requête, une pièce réservée).
- **Tests** : `tsc` propre (client, back-office) ; JS 34 (jetons, dont contrastes et plages de durées) + 22 (back-office, dont 6 de logique de vue d'ensemble) + 9 (formulaire client) ; niveaux statique/unitaire/contrat **9/9 verts** (`docs/evidence/tests-static+unit+contract-20261107T183113Z.txt`) ; suite navigateur complète : 120 réussis, 1 échec (`docs/evidence/jade-shell-e2e-20261107.txt`, résolu ensuite), dont 14 scénarios nouveaux (`customer-shell.spec.ts`, `admin-overview.spec.ts`) et les anciens adaptés (volet « Pourquoi cette pièce ? », « — » pour une période sans commande).
- **L'échec** : `admin.spec.ts` « alerte de stock bas… » : **cause établie et corrigée ensuite** (section suivante). Mon premier diagnostic (« l'alerte n'est jamais résolue, reproduit sans interface ») était **faux** : la sonde utilisait un jeton refusé (403) par `GET /v1/alerts` et n'avait rien lu.
- **Navigateurs et plateformes réellement testés** : Chromium de Playwright sous Windows 11, rendu web exporté, à 1440 px et 390 px. **Non testés** : Firefox, Safari/WebKit, Android, iOS, lecteur d'écran réel, clavier à l'écran d'un vrai téléphone.
- **Limites** : les autres écrans (catalogue, commandes, logistique, assistant) reçoivent les nouveaux jetons mais leur composition n'est pas refaite ; « Derniers dossiers » = parmi les 100 dossiers les plus récemment créés ; les indicateurs utilisent une fenêtre glissante alors que les liens `period` des commandes utilisent des jours civils Europe/Paris (écart < 1 jour, libellé explicite).

## Alerte de stock lente : cause, correctif, période alignée, en-tête mobile (2026-11-07, suite)
Analyse complète et chronologie : [evidence/stock-alert-latency.md](evidence/stock-alert-latency.md) (sonde rejouable : `python scripts/probe_stock_alert.py`).
- **Cause établie** : ni la publication Kafka (offsets attribués immédiatement), ni la mise à jour de l'alerte (logique correcte, base et API cohérentes) : le **retard de traitement** de Spark. Les tables Delta n'étaient jamais compactées (`curated` : 1 601 fichiers de 8 Ko ; `raw` 2 551 ; `stock_levels` 687 ; `alerts` 729) et chaque lot relit toute la table (déduplication 24,5 s, niveaux de stock 16,3 s mesurés), d'où des lots de 20 à 45 s pour 5 s visées ; trois étages enchaînés. Délais avant correctif : alerte ouverte en **60,3 s**, résolue en **42,3 s** (test limité à 90 s au total).
- **Correctif** (`Backend/data-platform/streaming/pipeline.py`) : compaction automatique `OPTIMIZE` (sans `VACUUM`) : fil de maintenance toutes les 60 s pour les tables en ajout seul, compaction dans le lot juste après le `MERGE` pour les autres tables. Délais après correctif : ouverture **21,1 s**, résolution **18,6 s** (sonde) ; 15,3 s / 19,3 s (test d'intégration).
- **Vérifié** : scénario navigateur rejoué (réussi) ; niveau `data` complet **31/31** (`docs/evidence/tests-data-20261107T210254Z.txt`) ; deux nouveaux tests (budget de latence 45 s par transition ; tables compactes ≤ 100 fichiers) ; un test existant (`time_travel`) corrigé : son `from conftest import` tardif résolvait un autre `conftest` dans une exécution groupée (erreur de test, pas de régression de données).
- **Période du lien « Commandes » alignée** : le tableau de bord transmet maintenant la fenêtre **exacte** qu'il affiche (`/orders?from=…&to=…`, ISO UTC, demi-ouverte [début, fin[ comme `created_at >= from AND created_at < to` de l'API) au lieu de jours civils ; la page Commandes l'applique après validation (format, ordre, 62 jours au plus) et l'annonce. Le compte des paiements refusés et `splitPeriods` utilisent la même règle. Testé : 3 tests unitaires purs, une commande réelle créée puis comptée (tableau de bord = page = API), une commande **à la borne** (incluse en bas, exclue en haut, côté API et côté page), et la fenêtre du tableau de bord avec **horloge figée** et commandes simulées à T−24 h−1 ms, T−24 h, T−1 ms, T (seules les deux du milieu comptent ; le lien porte exactement T−24 h et T). Au passage : `CountUp` utilisait `Date.now()` (animation bloquée par une horloge figée) : il utilise maintenant `performance.now()`.
- **Interface** : en-tête mobile compact (sous-titre masqué, période sur une ligne, détail de fraîcheur replié ; premier indicateur à moins de 330 px du haut au lieu de ~380 px) ; carte « À traiter » qui épouse son contenu (la hauteur imposée par `flexBasis` rognait la dernière ligne) ; vérifié à 1440 px (barre latérale ouverte et réduite) et 390 px.
- **Tests exécutés** : navigateur **back-office 62/62** (`docs/evidence/admin-e2e-20261107-c.txt`) et **client 63/63** (dernier passage complet : `docs/evidence/jade-shell-e2e-20261107-b.txt`, où 3 scénarios admin avaient échoué parce que mes nouveaux tests appelaient `helper setup`, qui purge les produits d'essai communs ; corrigé, back-office rejoué en entier) ; statique, unitaire et contrat 9/9 (`docs/evidence/tests-static+unit+contract-20261107T210628Z.txt`). Chromium sous Windows 11 uniquement.
- **Limite** : `OPTIMIZE` réécrit tous les fichiers de la table à chaque passage ; sans effet à cette échelle (~1 Mo), à revoir si les volumes grossissent. Le pipeline reste au-dessus de sa cadence visée (5 à 14 s par étage).


## Recette fonctionnelle des innovations A1–A10 (2026-11-08)
Rapport, matrice et preuves : [evidence/innovations-acceptance/RAPPORT.md](evidence/innovations-acceptance/RAPPORT.md) (commandes de rejeu : `README.md` du même dossier). **Audit sans modification du code applicatif** : scripts `scripts/acceptance_*.py`, `tests/e2e/shots-acceptance.mjs`, données isolées « Machine ACC… » / `RL-TST-ACC-*` (annulées ensuite), achats simulés.
- **Version testée** : empreinte des sources Python = code des conteneurs (4 services) ; sources Java antérieures aux images ; exports web à jour (`version.json`).
- **Résultat** : 230 contrôles attendu/observé, 229 conformes, 1 écart (A6 : ouverture d'une liste filtrée par l'assistant, reproduit 0/2 puis 1/3). Statuts : **vérifiés de bout en bout** A1, A2, A3 (pièce principale), A4 (règles V1), A5 ; **vérifiés partiellement** A6 (Llama local ; Foundry **bloqué**, jamais exécuté), A8 (calcul recomposé à l'identique mais données synthétiques et évaluation non indépendante), A9 (cycle simulé complet mais pièce principale seulement) ; **prévus** A7 et A10 (aucun code).
- **Rupture du parcours transversal** : demande → contrôle → proposition → assistant → plan `multi` → brouillon : tout aboutit, mais le brouillon soumis ne contient pas la pièce complémentaire que le plan `multi` achète.
- **Écarts relevés** : brouillon A9 et outils de l'assistant en mode `single` ; `repair.matched` republié à chaque recherche rejouée ; prévision A8 qui ignore les sorties des produits inactifs (6 pièces sur 19 pour les accessoires) ; fiche A1 (urgence, échéance, quantité, pièces jointes) non couverte.
- **Suites existantes rejouées** : unitaires repairs 75, assistant 97 ; intégration repairs + assistant 68 réussis (11 min).

## Correctifs A5 → A9 → A6 (2026-11-08, passe 2 de la recette)
Détail, tableau avant/après et parcours rejoué : [evidence/innovations-acceptance/RAPPORT.md](evidence/innovations-acceptance/RAPPORT.md) §2bis.
- **Cause** : le moteur complémentaire était perdu à l'appel du plan par le brouillon (plan `single`), pas dans la canonisation ni en base. **Corrigé** : plan multi avec couverture `STOCK`/`PURCHASE` par pièce ; brouillon `parts=multi` (lignes d'achat du plan avec dossier, référence, quantité, coût ; pièces en stock identifiables sans ligne d'achat ; `INCOMPLETE_COVERAGE` à la soumission) ; mode `single` inchangé ; assistant : `get_repair` (principale + complémentaires), plan et brouillon multi par défaut, `get_repair_procurement` ; navigation explicite par règles (`intents.py`) avec action structurée, droits avant, confirmation après par l'adresse réellement atteinte.
- **Vérifié** : unitaires repairs 79, assistant 165 ; intégration assistant 35/35 (vrai Llama) ; navigateur `admin-assistant-navigation` 8/8 ; recettes A5 24/24, A6 19/19 + 12/12, A9 29/29, parcours transversal 8/8 ; static, unit, contract verts.
- **Régression rejouée** : intégration `repairs` 52/52 ; suite navigateur complète 134 réussis + 2 échecs corrigés (un test devenu obsolète par la navigation explicite, une course de lecture d'adresse) et rejoués 22/22 (`docs/evidence/innovations-acceptance/e2e-complet-20261108.txt`). Incident d'environnement : la mise à jour de Docker Desktop (29.9.2, magasin containerd) avait fait disparaître images et conteneurs (volumes intacts) ; corrigé en décochant « Use containerd for pulling and storing images ».

## Restructuration du dépôt « Backend / Frontend » et scripts de lancement (2026-11-13)
Demande : même organisation que le dépôt de référence `amlmbr/GestionSurveillance` (`Backend/`, `Frontend/`, README, scripts), services innovants séparés, un script pour tout lancer, un par moitié.
- **Déplacements** : `services/` → `Backend/services/` (services de base) ; `repairs-service` et `assistant-service` → **`Backend/innovations/`** ; fiches `innovations/` → `docs/innovations/` ; `data-platform`, `infrastructure`, `database`, `contracts` → `Backend/` ; `apps`, `packages` → `Frontend/`. Restent à la racine : `tests/`, `scripts/`, `docs/`, `compose.yaml`, `package.json` (espace de travail npm), `.env`.
- **Chemins corrigés** : `compose.yaml` (contextes de construction, montages), CI, `package.json` (espaces de travail), génération des types, Playwright, scripts et tests Python (`ROOT / "Backend" / …`), profondeurs `parents[N]`, documentation (86 fichiers réécrits par script, relus). Sauvegarde du code avant déplacement : `reloop-market-AVANT-restructuration.zip` (à côté du dossier du projet).
- **Scripts** : `start-all` / `stop-all` (racine), `Backend/start-backend` / `stop-backend`, `Frontend/start-frontend` / `start-frontend-dev` (`.ps1` Windows, `.sh` Linux/macOS) ; `scripts/up.py` gagne `--backend`, `--frontend`, l'arrêt des applications web et une alerte si Ollama est arrêté ; correction Windows (`npm.cmd`).
- **Documentation** : `README.md` réécrit sur le modèle du dépôt de référence (objectifs, architecture, structure, fonctionnalités, innovations, secteurs visés, installation pas à pas, lancement, tests, dépannage) ; `Backend/README.md`, `Frontend/README.md`, `Backend/innovations/README.md` ; `.gitattributes` (fins de ligne).
- **Périmètre sectoriel** : le projet vise machines à café professionnelles, **embarqué automobile** et **embarqué aéronautique** ; documenté dans le README. **Le jeu de données reste celui des machines à café** : aucune donnée automobile ou aéronautique n'a été créée.

## Thèmes clair / sombre, pages de connexion animées, table `products` locale (2026-11-13)
- **Thèmes** : jetons `lightColors` / `darkColors` (+ coque et statuts) ; `colors`, `shell`, `status` deviennent des variables CSS `var(--rl-…)` sur le web (le thème change à l'exécution, sans re-rendu) ; `installTheme()`, `useTheme()`, `ThemeToggle` (`Frontend/packages/ui/src/theme.tsx`) ; bascule dans la barre du haut des deux applications ; choix mémorisé (`localStorage`), « système » par défaut, transition de 220 ms supprimée si les animations sont réduites. 60 tests de contraste (dont **sombre** : texte ≥ 4,5:1, focus et contours ≥ 3:1).
- **Connexion** : composant `SignInPanel` (fond à halos animés, carte en fondu, marque, bascule clair/sombre) pour les deux applications ; **thème Keycloak** réécrit (jade, clair/sombre, bascule, halos animés ; corrige les champs sombres sur carte claire). Captures : `docs/evidence/themes/`.
- **Tests** : 8 scénarios navigateur (`theme-admin.spec.ts`, `theme-customer.spec.ts`).
- **Base locale** : `scripts/load_local_databases.py` crée `public.products` (30 lignes) et `public.product_compatibilities` (51) ; testé sur une base jetable. **À relancer par l'utilisateur sur son PostgreSQL local** (voir README).
- **Environnement** : horloge Windows en retard de ~4,8 s (source « Local CMOS Clock ») : fait échouer 2 tests sensibles à l'heure ; correction : `w32tm /resync` en administrateur.

## Catalogue multi-secteurs : automobile et aéronautique (2026-11-13, suite)
- **Demande** : le projet ne se limite pas aux machines à café ; ajouter des données pour l'embarqué automobile et l'embarqué aéronautique.
- **Choix** : réutiliser les 5 catégories génériques existantes (pompe, carte électronique, moteur, capteur, accessoire — `equipment_model` est déjà un texte libre, sans enum) plutôt que d'ouvrir un chantier de nouvelles catégories (validateur MongoDB, GraphQL, OpenAPI, intentions de l'assistant, étiquettes du Frontend). Noms d'équipements et de pièces **fictifs** (aucune marque réelle), même convention que les modèles café (« BrewPro », « EspressoLine »).
- **Fait** : `Backend/database/seeds/dataset.py` — `SECTORS` (automobile : 4 modèles de véhicule, 10 références ; aéronautique : 4 modèles d'appareil, 10 références) et `build_extra_sector_products()` (RNG dédiée `SEED+500`, **n'altère pas** le flux aléatoire du jeu café : mêmes 70 commandes, mêmes taux de remplissage 62 / 93,3 / 38 %, vérifié par la sortie de `dataset.py` avant/après). Catalogue + stock d'ouverture + mouvements (`RECEIPT`) + événements d'outbox ; **aucune commande, réservation ni paiement simulés** pour ces 20 références (volontaire : le moteur de simulation chronologique reste dédié au café pour ne rien changer à son historique déjà testé).
- **Écueils corrigés** :
  - Les capacités d'entrepôt, fixées à la toute première charge (`ON CONFLICT DO NOTHING`), ne grossissaient pas avec le nouveau stock → `CheckViolation` (« capacité de l'entrepôt 2 dépassée »). Corrigé par une mise à jour qui **augmente seulement** `capacity_units` si la valeur recalculée (café + nouveaux secteurs) est supérieure à l'existante (jamais de réduction, sans effet sur un environnement neuf).
  - Les mouvements de stock n'étaient insérés qu'à la toute première charge (table vide) : les nouvelles références, ajoutées après coup, n'auraient jamais eu leurs mouvements. Corrigé par un lot « extra » (marqué `batch="extra"` sur chaque mouvement), inséré de façon idempotente par référence (indépendant de l'état du lot café) — vérifié : `test_stock_equals_sum_of_movements` passe pour les 50 produits.
- **Vérifié (pile réelle)** : 143 tests `tests/integration/db` + `tests/contract` verts ; catalogue GraphQL : 50 produits (`category`/`compatibility` corrects, filtre texte "automobile" → 10 résultats) ; stock PostgreSQL des nouvelles références (`GET /v1/inventory`) ; dossier de réparation créé sur « Citadine E-Compact 1 » → `NO_MATCH` honnête (les 4 pièces candidates sont écartées : « aucun exemplaire contrôlé »), puis annulé ; recette A1,A2,A3,A4,A5,A6,A7,A8,A9,A10 et parcours transversal rejoués en entier (seul A10 avait un faux positif — un fichier `.pyc` compilé de `dataset.py` capté par le scanner de recette — corrigé : `__pycache__` exclu) ; statique/unitaire/contrat verts.
- **Texte sectoriel neutre** : `SYSTEM_PROMPT` de l'assistant (`Backend/innovations/assistant-service/app/services/agent.py`) et l'illustration d'accueil (`Frontend/packages/ui/src/art.tsx`, légende seulement) ne mentionnent plus que le café.
- **Non fait** : exemplaires certifiés pré-chargés pour ces 20 références (comme pour le café : la certification vient des flux réels, pas du jeu de données) ; simulation de commandes/paiements ; contrôles qualité spécifiques à l'aéronautique (numéro de série réglementaire, traçabilité renforcée).

## Refonte de la structure des services et conformité Bloc 1 (2026-11-20)
- **Demande** : audit technique et structure des dossiers conformes aux supports et au dépôt de référence, inventaire exact des technologies (Gateway, moteur GraphQL), matrice RNCP C1.1–C2.4, déroulé de soutenance de 10 minutes. Rapport complet : `docs/evidence/refonte-structure-20261120/RAPPORT.md`.
- **Réalisé** :
  - Java : paquets `com.reloop.<domaine>` (groupId `com.reloop`), couches `controllers / dto (…Request, …Response) / services / repo / sec / config / exceptions`, `clients` (orders), `entity` et `mapper` seulement quand utiles ; SQL sorti des services vers `repo/` (97 fichiers sous `src/main`, contre 37). ADR-012.
  - Python : `routers / schemas / services / repositories / clients / security / core / exceptions` pour les 4 services, `graphql/` pour le catalogue (Strawberry, 8 fichiers) ; services métier ajoutés là où les routeurs touchaient le dépôt (`DashboardService`, `ConversationService`, `ProposalService`).
  - Documentation : inventaire des technologies, structure, feuille de route gRPC/MCP + contrat `.proto` **proposé**, comptes techniques par appel, matrice RNCP, démonstration de 10 minutes ; fiches A1–A10 déplacées dans `docs/innovations/` avec une carte de repérage.
  - Outils : `scripts/maven_test.py` (+ niveau `java` de `run_tests.py`), `scripts/export_corporate_ca.py`, test de garde `tests/contract/test_layering.py` (18 tests), 18 tests JUnit.
  - Changement de comportement : le refus 403 est journalisé avec l'identité (sub, rôles), la méthode et le chemin (jamais le jeton) ; prise en charge facultative d'un certificat d'intermédiaire TLS dans `Backend/services/Dockerfile`.
- **Vérifié** (code final) : static, unit (299), java (18), contract (24) verts ; intégration 533/534 (l'échec = horloge, voir ci-dessous) ; avant refonte 234/234 sur les services Java et Python, après 234/234 ; data 31/31 (30 en passe complète + le test `test_real_order_flows_through_the_whole_chain_once` corrigé et rejoué seul : le lac gardait d'anciens événements au même `order_id`) ; e2e 141/141 (140 + 1 test sensible à l'heure rejoué seul) ; recette A1–A10 + parcours transversal 230/230 (229/230 en passe complète, écart de durée A3 pendant une suspension de la machine, A3 rejouée 21/21).
- **Non fait / constats** : gRPC et MCP absents (contrats proposés) ; Azure/Foundry jamais exécuté ; pseudonymisation = minimisation à la source ; haute disponibilité non démontrée ; CI jamais exécutée ; suppression d'un brouillon catalogue toujours refusée (aucun client HTTP branché sur orders-service).
- **Environnement** : Avast intercepte le TLS (conteneurs : « PKIX path building failed ») → `corporate-ca.pem` ; horloge hôte en retard de 4 s sur la VM Docker : `test_access_token_actually_expires` échoue (`w32tm /resync` en administrateur).

## Migration de la gateway vers NGINX Open Source (2026-11-20)
- **Demande** : remplacer Spring Cloud Gateway par une API Gateway NGINX unique (routage, contrôle JWT, limitation d'appels), sans module commercial, puis recette complète et audit de conformité.
- **Réalisé** : `Backend/gateway/` (NGINX 1.28.3 `alpine-otel`, `routes.conf`, gabarits, extraits), `Backend/services/gateway-auth-service/` (validateur JWT FastAPI/PyJWT appelé par `auth_request`, échec fermé), compose (profil `rollback` pour l'ancienne gateway, `nginx-exporter`), Prometheus, collecteur (spanmetrics), tableau Grafana, ADR-013, tables avant/après, runbook de retour arrière, README de la gateway.
- **Vérifié** : gateway Spring de référence 18/18, **mêmes tests sur NGINX 18/18** ; contrat 38 ; unitaires dont validateur 23 ; intégration **553 réussis / 1 échec** (horloge) ; données **31/31** ; navigateur 139 + 1 relancé seul ; recette A1–A10 **231/231** ; recette via NGINX 5/5 ; matrice d'accessibilité **31/31** ; chaîne requête → trace → Kafka → raw → curated → indicateur (504 → 505) ; retour arrière exécuté (21 s / 9 s) ; surcoût mesuré ≈ +3,7 ms (Spring : ≈ +17 ms). Preuves : `docs/evidence/migration-nginx-20261120/` (RAPPORT.md).
- **Constats** : `limit_req` précède `auth_request` et ne s'évalue qu'une fois par requête (zones dans `@routed`) ; `X-Simulate-Payment` n'est plus utilisable via la gateway (par conception) ; lien commande ↔ exemplaire absent.
- **Non fait / bloqué** : correctif d'horloge (`w32tm /resync`, administrateur) ; CI jamais exécutée ; démarrage depuis machine vierge ; HA ; TLS ; gRPC/MCP absents, Azure NOT_CONFIGURED ; images des diapositives non examinées.
- **Prochaine action** : appliquer `w32tm /resync`, rejouer le test d'expiration ; décider du sort du module Spring (conservé pour le retour arrière) après une période d'observation.

## Clôture Market : catalogue produits, interfaces, film d'accueil, fiabilité des tests (2026-11-20)
- **Demande** : matrice de conformité Market reliée aux documents, tests instables corrigés, reproductibilité, catalogue multisectoriel avec tableau Produits et fiches illustrées, interfaces cohérentes, film d'accueil avec voix française, recette sur le code final.
- **Réalisé** : [matrice de conformité Market](market-conformance-matrix.md) (références aux diapositives et sections ; `Market (1).pptx` et `Projet_final_Market (1).docx` identiques aux versions sans suffixe) ; catalogue : secteur, famille, marque, référence fabricant (contrat GraphQL, validateur Mongo, index, jeu de démonstration) ; back-office : tableau Produits (bureau) et cartes (téléphone) avec disponibilité lue auprès de Stock ; front-office : filtre secteur, fiche avec identité et compatibilités sourcées ; héros d'accueil neutre entre secteurs ; film d'accueil (MP4 + WebM, affiche, sous-titres alignés, transcription) ; test d'expiration réécrit sur l'horloge de Keycloak ; scénario du lien Commandes rendu robuste ; [disponibilité et pannes](architecture/disponibilite-et-pannes.md) ; ADR-014 ; annexe D du dossier technique (`.docx`).
- **Trouvailles** : le pipeline CI exécuté dans un dossier neuf a révélé **deux conflits de dépendances Python** (`jsonschema`, `python-dotenv`) qui cassaient une installation propre, et une **erreur YAML** introduite dans `ci.yml` ; corrigés ; le pipeline n'a toujours jamais tourné sur GitHub.
- **Vérifié / non vérifié / limites** : voir [le rapport](evidence/cloture-20261120/RAPPORT.md).

## Refonte visuelle, première tranche : accueil, cartes, fiche, tableau Produits (2026-11-23)
- **Demande** : skill `reloop-design-system` ; diagnostic, captures avant, refonte de l'accueil, des cartes produit, de la fiche et du tableau Produits, photos réelles autorisées, vérification des parcours.
- **Réalisé** : accueil recomposé (bandeau jade + dégradé thermique + photo légendée, film en verre strié, secteurs sur trame technique avec nombres réels), cartes et fiche avec photos de famille légendées ou « Photo indisponible », zoom accessible, tableau Produits avec vignettes et structure ARIA corrigée ; 10 photos Wikimedia Commons (manifeste, licences, variantes AVIF/WebP/JPEG) ; modèle `images[]` étendu (crédit, identifiant, représentation, dimensions) côté Mongo/GraphQL/seed ; composants `ProductPhoto`, `ThermalSurface`, `FlutedGlass`, `Caustics`, `BlueprintGrid` (repli uni sur natif). Chemins du skill adaptés à `Frontend/` et `Backend/` ; aucune seconde arborescence.
- **Défauts trouvés par les mesures et corrigés** : débordement d'une entrée de secteur à 390 px ; police par défaut (Times) sur des `<span>` bruts ; boutons citron illisibles en thème sombre (1,03:1) ; `tablist` sans onglets, `radio` sans `aria-checked`, tableau sans cellules ni en-têtes (axe).
- **Vérifié** : typage, 69 tests de jetons, e2e 160 réussis puis 52 rejoués après correctifs (voir le rapport), axe-core 0 violation sur les 4 écrans à 390/1440 px, contrastes sur fonds composés (4 éléments, ≥ 10:1), cibles ≥ 24 px, Web Vitals de laboratoire (LCP 530–830 ms, CLS ≤ 0,012).
- **Non vérifié / limites** : mobile natif, lecteur d'écran, Firefox/Safari ; INP ; mesures « avant » de performance ; photos d'exemplaire/modèle exact (toutes de niveau « famille », 24/47 références sans photo) ; autres écrans non refondus ; démarrage depuis machine vierge.
- **Environnement** : Docker Desktop s'est arrêté ; `compose --profile core up -d` ne remonte pas `data` ni `observability` (4 échecs e2e pipeline sinon).
- Détail : [direction artistique](design/reloop-art-direction.md), [assets](assets/README.md), [rapport](evidence/cloture-20261120/RAPPORT.md), preuves `evidence/design-20261123/`.
- **Échecs d'intégration de l'assistant : causes établies et corrigées** — génération locale sans plafond (boucle de répétition, 3 650 jetons avant timeout) → `num_predict` plafonné ; question de procédure jamais routée vers la recherche documentaire (déterministe) → garde `PROCEDURE_INTENT`. Assistant 35/35 sur 3 passes, unitaires 167/167, e2e assistant 14/14 ; niveau integration complet non rejoué d'un seul tenant (rapport §2.2).

## Validation globale sur le code final (2026-11-23)
- **Demande** : effets des correctifs de l'assistant, profils démarrés, passes complètes séquentielles (intégration, e2e, recette), puis démarrage isolé, CI locale, matrice Market, SQL/sauvegarde/Lakehouse/résilience, pseudonymisation, dossier .docx et soutenance.
- **Réalisé** : détection de troncature des réponses plafonnées (« […] » + limite) et garde « question de procédure » sans amputer les demandes mixtes ; 13 tests d'intégration de comportement + tests unitaires (170) ; intégration complète **575/575** ; e2e **168/168** (1re passe 167/168, test d'animation expiré sous charge, rejoué en entier) ; recette A1–A10 **231/231** ; données/Lakehouse **32/32** (1re passe 31/32 : défaut du test d'arrêt de Kafka, qui suivait un numéro de commande réutilisé) ; sauvegarde/restauration et EXPLAIN rejoués ; job CI `fast` local vert ; démarrage isolé sur copie vierge réussi avec certificat d'entreprise.
- **Corrigé** : `start-all.ps1` retournait 0 malgré l'échec ; README (dépendances de test, TLS) ; le test Kafka ; garde de procédure (caractère de contrôle dans une regex).
- **Non fait / limites** : pseudonymisation de `customer_id` (balayage : 0 e-mail), CI GitHub, PDF et nombre de pages du dossier, répétition de la soutenance, A7/A10, Azure, mobile natif, lecteur d'écran.
- Détail : [validation-20261123/RAPPORT.md](evidence/validation-20261123/RAPPORT.md).

## Clôture : pseudonymisation, Keycloak, Git/CI, dossier Word, répétition (2026-11-24)
- **Demande** : relire l'exigence de pseudonymisation du support et l'implémenter en staging ; comparer Keycloak (recréé) à sa configuration versionnée ; vérifier Git/GitHub et la CI distante ; finaliser le dossier Word et son PDF ; préparer la répétition.
- **Réalisé** : pseudonymisation HMAC-SHA256 à clé hors dépôt dès staging (`customer_code`, payload et quarantaine, sans clé le pipeline refuse de démarrer), migration depuis raw, ré-identification contrôlée, ADR-015, contrat `x-lake`, 14 + 7 + 1 tests, données 39/39 ; `scripts/keycloak_compare.py` : 0 divergence de sécurité ; actionlint 0 erreur, copie à blanc d'un premier commit sans fichier sensible ; dossier de 21 pages (Word), PDF, figures et passerelle corrigées ; `docs/soutenance/repetition-chronometree.md`, `scripts/demo_precheck.py` (17/17).
- **Vérifié (code final)** : intégration 575/575 (12/12), e2e 168/168, données 39/39 ; assistant 48/48 après lecture tolérante d'un nombre transmis en texte.
- **Incidents d'environnement** : ports réservés par Windows (MongoDB 58017, Ollama 11600), `docker logs --since` vide pour d'anciens conteneurs, Ollama arrêté (28 tests ignorés) : passes défaillantes conservées.
- **Bloqué / non fait** : équipe du dossier (information absente), CI distante (pas d'accès GitHub, aucun dépôt), répétition chronométrée non réalisée, raw non pseudonymisée / sans chiffrement, compte Keycloak local `moubarak` à traiter.
- Détail : [CLOTURE-20261124.md](evidence/validation-20261123/CLOTURE-20261124.md).

## Phase 2 : assistants client et personnel, rapports, réceptions, automatisations, routeur (2026-11-25)
- **Demande** : assistant client isolé, assistant personnel enrichi (rapports, sous seuil, plan de réapprovisionnement), réceptions de stock idempotentes (CSV/XLSX/JSON), harnais d'agent fiable, routeur LLM avec repli, contexte et caches, interface, observabilité, tests par étapes A à E et tableau de clôture.
- **Réalisé** : état restaurable de la version validée ; assistant client (public séparé, règles sans modèle, identité = jeton) ; `reporting.py`/`exports.py` (calcul déterministe, XLSX/CSV/JSON/MD relus) ; réceptions (`receipts.py`, `receipt_service.py`, V3) avec vérification avant rejeu et politique automatique désactivée par défaut ; `automations.py` (fenêtres idempotentes) ; routeur étendu (Azure 2, OpenRouter, politique de données, sonde, journal) ; `context.py` (budget, résumé contrôlé, cache documentaire isolé) ; états `partial`/`interrupted`/`awaiting_approval`, reprise ; préférences explicites ; écrans Rapports et Réceptions ; contrats OpenAPI ; ADR-016 à 019.
- **Défauts trouvés par l'essai réel et corrigés** : formes de réponse du service Stock en snake_case (la vérification « après issue inconnue » aurait été aveugle) ; privilège `DELETE` absent sur `report_files` (remplacé par un UPSERT) ; aide client sans source documentaire dans le résultat ; arrêt à tort d'un lot sur un refus définitif.
- **Non fait / limites** : Azure, second Azure, OpenRouter jamais exécutés (NOT_CONFIGURED) ; identité de service des automatisations non créée (ordonnanceur non vérifié) ; pas d'envoi de rapport ni de PDF ; LiteLLM non exécuté (installation échouée derrière le proxy TLS) ; prompt caching Azure non mesuré.
- Détail et tableau final : [phase2-20261124/RAPPORT.md](evidence/phase2-20261124/RAPPORT.md).


## Écarts par rapport aux cours : gRPC, REST, GraphQL, idempotence, structure, CI, Kubernetes (2026-12-07)
- **Demande** : vérifier la structure et les règles des cours (idempotence, découverte et registre de services, saga, GraphQL, gRPC, REST), puis corriger les écarts : gRPC, un Dockerfile par service Java, CI à chaque commit, `.env.example` par service, `models/` + Alembic côté Python, limites d'idempotence, `_links` / `Location` / `Deprecation` / `Sunset`, DataLoader, registre de services avec Kubernetes.
- **Réalisé** : gRPC entre services (stock 9090) ; service Java renommé `stock-service`, un Dockerfile par service, `.env.example` par service, `models/` et Alembic côté Python (ADR-022) ; REST et DataLoader (ADR-023) ; purge des clés d'idempotence, clé du chat conservée en base, 41 POST classés ([idempotence](idempotence.md)) ; `git init` local, crochet `pre-commit` (`ci/`) ; cluster `kind` et manifestes (ADR-024, `scripts/k8s.py`) ; [structure des dossiers](architecture/structure-des-dossiers.md).
- **Défauts trouvés et corrigés** : deux clôtures simultanées d'une réparation écrivaient deux événements ; premier appel gRPC en échec après un redémarrage de stock ; tests de réception qui laissaient un produit orphelin ; Tab pouvait sortir du tiroir avant la mise au point initiale ; deux tests navigateur périmés ou dépendants de l'ordre.
- **Vérifié** : statique, unitaires, contrats (49), JUnit : verts ; intégration 713 réussis, 3 échecs, 4 ignorés (`evidence/tests-static+unit+contract+java+integration+data-20261207T154235Z.txt`), les 3 échecs réussis au rejeu (`evidence/tests-integration-rejeu-20261207.txt`), puis 1 test de purge des clés ajouté et réussi ; données 39/39 avec l'observabilité démarrée (`evidence/tests-data-20261207T175031Z.txt`) ; Kubernetes : 4 tests sur un cluster réel (`evidence/kubernetes-20261207.txt`), cluster supprimé ensuite.
- **Non exécuté / limites** : CI GitHub (aucun dépôt distant) ; `scripts/build_demo_images.py` ; tests Kubernetes non rejoués après le dernier correctif gRPC ; navigateur : passe complète 175 réussis / 6 échecs, puis échecs corrigés et fichiers concernés rejoués (pas de seconde passe complète) ; deux tests d'assistant intermittents avec le petit modèle local ; lecture du code seule pour une partie des POST.
- **Décidé** : pas d'`auth-service`, Keycloak conservé (choix remplacé le même jour : voir la section suivante).
- **Bloqué / à décider** : `.env` désigne Ollama sur le port 11600 alors qu'il répond sur 11434 (non modifié).
- **Prochaine action** : premier commit local (à la demande), puis corriger le port Ollama dans `.env`.

## Limites restantes et auth-service (2026-12-07, suite)
- **Demande** : corriger les limites (gRPC sans TLS, aucune route dépréciée, DataLoader sur la seule disponibilité, POST vérifiés par lecture, Kubernetes non rejoué), créer `auth-service` et documenter Keycloak (accès, identifiants, rôles, jetons).
- **Réalisé** : `auth-service` façade devant Keycloak (ADR-025, [guide](../Backend/services/auth-service/README.md), `scripts/auth_demo.py`) ; gRPC en TLS serveur (certificats dans des volumes Docker) ; `Product.compatibleProducts` avec second DataLoader ; `POST /v1/assistant/local/probe` dépréciée (arrêt le 2027-06-07) ; les 45 POST du contrat reliés chacun à un test ([idempotence](idempotence.md)) ; manifestes Kubernetes pour `auth-service` et le TLS.
- **Défauts trouvés et corrigés** : une correspondance de réparation relancée sans changement réécrivait un événement ; le générateur d'événements réutilisait un numéro de référence déjà présent dans le lac, donc aucune alerte de stock bas (deux échecs navigateur).
- **Vérifié** : statique, unitaires, contrats (53), JUnit verts ; intégration **742 réussis, 0 échec, 6 ignorés** (les tests Kubernetes, joués à part) ; Kubernetes **6/6** (`evidence/kubernetes-20261207-tls.txt`) ; navigateur **180 réussis, 1 échec** (alerte de stock bas), réussi après correctif du générateur (`evidence/tests-e2e-20261207T202635Z.txt`, `tests-e2e-rejeu-alerte-20261207.txt`) ; données **39/39** après ce correctif (`evidence/tests-data-20261207T205138Z.txt`), contre 38/39 à la passe précédente, où un délai d'alerte dépassé n'a pas de cause établie (`evidence/tests-static+unit+contract+java+integration+data-20261207T195707Z.txt`).
- **Limites** : pas de mTLS, REST interne sans TLS, certificat gRPC sans rotation ; les applications web ne passent pas par `auth-service` ; envois simultanés testés seulement pour commandes, réservations, paiements et clôture de réparation ; pas de seconde passe navigateur complète après le correctif du générateur ; CI GitHub non exécutée.
- **Port Ollama corrigé** (accord de l'utilisateur) : `ASSISTANT_OLLAMA_URL` de `.env` passe de 11600 à 11434, ainsi que le port par défaut des tests et du pré-contrôle ; assistant 13/13 avec le modèle local sans surcharge (`evidence/tests-assistant-ollama-11434-20261207.txt`).
- **Prochaine action** : premier commit local (à la demande).

## Limites suivantes : TLS mutuel, arrêt de route, GraphQL web, envois simultanés, Kubernetes autonome (2026-12-07, fin)
- **Demande** : corriger les limites restées dans la matrice.
- **Réalisé** : gRPC en TLS mutuel avec renouvellement automatique ; 410 à la date de `Sunset` ; accueil, catalogue et fiche en GraphQL ; un test d'envois simultanés pour chaque POST ; PostgreSQL, MongoDB, Keycloak et certificats dans le cluster.
- **Défaut trouvé et corrigé** : un double clic sur « accepter » une proposition de réparation rendait au stock l'exemplaire que le premier envoi venait de réserver.
- **Vérifié** : envois simultanés (services 5, réparations 5, assistant 12) ; Kubernetes (`evidence/kubernetes-20261207-autonome.txt`).

## Dernières limites : révocation, route retirée, favoris et panier, deux instances, trois nœuds (2026-12-08)
- **Demande** : faire tout ce qui restait.
- **Réalisé** : révocation d'un certificat client et changement d'autorité sans coupure (ADR-021) ; route dépréciée retirée avant sa date annoncée, la passerelle répond 410 ; favoris et panier en une requête GraphQL `productsByIds` (ADR-023) ; deux instances par service avec `compose.replicas.yaml` ([idempotence](idempotence.md)) ; Kubernetes à trois nœuds, deux copies par service, certificats par `Secret` avec un droit limité à ces trois `Secret` (ADR-024).
- **Défauts trouvés et corrigés** : un favori retiré du catalogue disparaissait sans message ; une instance de l'assistant qui démarrait interrompait les tâches des autres ; une annulation reçue ailleurs n'arrêtait pas le travail ; l'arrêt de l'assistant fermait la base avant la fin de ses tâches ; la mise en maintenance d'un nœud donnait des 503 (8 sur 111 appels), corrigé par un délai `preStop` de 5 s.
- **Vérifié** : campagne complète (`evidence/tests-static+unit+contract+java+integration+data+e2e-20261208T130530Z.txt`) : statique, unitaires, contrats (55) et JUnit verts, données **39/39**, navigateur **183/183**, intégration **764 réussis, 4 échecs**, 15 ignorés (Kubernetes et deux instances, joués à part). Les 4 échecs viennent d'une mise en veille du PC pendant la campagne (jetons expirés). La correction de l'arrêt de l'assistant est postérieure : ses tests unitaires (310) et d'intégration (112) ont été rejoués (`evidence/tests-assistant-apres-veille-20261208.txt`), pas la campagne entière. Kubernetes **13/13** (`evidence/kubernetes-20261208-trois-noeuds.txt`) ; deux instances (`evidence/deux-instances-20261208.txt`).
- **Limites** : autorité de certification locale, révocation manuelle ; trois nœuds sur une seule machine, bases et Keycloak en un exemplaire ; aucun hébergement distant ; REST interne sans TLS ; CI GitHub non exécutée.
- **Environnement** : un fichier journal Docker abîmé faisait échouer deux tests d'audit (conteneur recréé) ; la veille de Windows doit être désactivée avant une campagne.
- **Fait ensuite** : branche fusionnée dans `main` à la demande.

## Dossier et soutenance (2026-12-08, suite)
- **Demande** : mettre à jour le dossier et la soutenance.
- **Réalisé** : sources du dossier (passages périmés, annexe F, figure d'architecture dont une flèche fausse du paiement vers MongoDB), notes de soutenance, matrice des compétences.
- **Vérifié** : Word et PDF régénérés, **23 pages** (limite 15 à 25), annexe F au sommaire ; mise en page contrôlée sur les vignettes des pages. Contrôles `secret_scan.py` et `check_headers.py` relancés. Les tests applicatifs n'ont pas été relancés : aucun code applicatif n'a changé.
- **Défaut d'outillage** : `export_pdf.ps1` a laissé Word bloqué sans fenêtre à plusieurs reprises ; chemins passés en chaînes simples et étapes affichées, puis deux exports réussis de suite. Cause non établie.
- **Non fait** : nom de l'équipe sur la page de garde ; répétition de la soutenance. Commit fait ensuite à la demande, sur la branche `dossier-soutenance-20261208`.

## Streaming gRPC et pipeline dans Kubernetes (2026-12-08)
- **Fait** : `StreamStockMovements` (streaming serveur, migration `inventory` V3, [mesure](evidence/grpc-streaming-20261208.txt)) ; `insights`, Kafka, MinIO, relais et Spark dans le cluster, **tests/k8s 15/15** ([preuve](evidence/kubernetes-20261208-pipeline.txt)) ; dictionnaire, ADR-021/024, sources du dossier, soutenance et matrices mis à jour.
- **Pause à la demande (PC éteint)** pendant l'intégration, puis reprise. Statique, unitaires et Java passés avant la pause.
- **Vérifié à la reprise** ([preuve](evidence/tests-streaming-integration-20261208.txt)) : contrats 55/55, intégration services 365/365, réparations 74/74, base 143/143 (après suppression, avec accord, d'un client de test sans commande resté de la campagne interrompue). Word et PDF régénérés (23 pages).
- **Non rejoué** : intégration auth et assistant, données, navigateur. **Restes** : 4 produits de test (`scripts/test_residue.py`). Commit fait ensuite à la demande, sur la branche `streaming-kubernetes-20261208`.

## Recommandation séparée dans repairs-service (2026-12-08)
- **Demande** : séparer la recommandation dans ses propres fichiers. Aucun changement de comportement, aucun modèle entraîné (règles, optimisation, lissage exponentiel).
- **Réalisé** : `routers/recommendations.py`, `services/recommendation_service.py`, calculs en `part_recommendations.py` (A4), `purchase_plan.py` (A5) et `demand_forecast.py` (A8) ; règle de visibilité partagée dans `services/visibility.py`. Toujours dans `repairs-service` (pas de nouveau service).
- **Vérifié** ([preuve](evidence/tests-separation-recommandation-20261208.txt)) : contrat exposé et sortie de l'évaluation identiques avant et après ; unitaires 92, contrats 55, intégration réparations 74/74.

## « Souvent acheté avec » et remises (2026-12-08)
- **Demande** : recommander un autre produit à l'achat, avec une remise sur celui-ci, à partir d'un vrai modèle entraîné.
- **Réalisé** : modèle « item2vec » entraîné sur des paniers **simulés** ; `GET /v1/recommendations/basket` ; offres, devis et remise dans `orders-service` (migration V2), dans le même panier ou 30 jours après un achat ; boutique (fiche, panier, récapitulatif, commande) ; `scripts/publish_offers.py` (75 offres publiées sur la pile locale). Décision et mesures : [ADR-026](adr/ADR-026-recommandation-achats-et-remises.md).
- **Vérifié** ([preuve](evidence/tests-recommandation-achats-remises-20261208.txt)) : statique, unitaires, contrats et JUnit 13/13 ; intégration base 143/143, services 371 puis les 6 échecs corrigés et rejoués, réparations 74/74 ; navigateur boutique 95/95.
- **Limites** : données simulées, modèle à peine meilleur qu'un comptage ; publication manuelle ; scénario « après achat » vérifié au navigateur avec une liste de suggestions simulée (prix et remise réels).
- **Non rejoué** : navigateur back-office, intégration auth et assistant, données, Kubernetes (la variable `REPAIRS_ORDERS_URL` y est ajoutée mais pas essayée). **Restes** : 1 produit de test (`scripts/test_residue.py`). Commit fait ensuite à la demande, sur la branche `recommandation-remises-20261208`.

## Produit ajouté après l'entraînement (2026-12-08)
- **Demande** : un nouveau produit (par exemple un moteur aéronautique) doit être recommandé, et le modèle réentraîné.
- **Réalisé** : vecteur estimé pour un produit nouveau (marqué « estimé ») ; `scripts/retrain_recommendations.py` (catalogue et commandes actuels).
- **Vérifié** : unitaires réparations 99, contrats 55, `test_offers.py` 5/5 sur la pile (moteur d'essai créé puis purgé) ; réentraînement essayé sans mise en service (modèle 0,858, comptage 0,867 : jeu égal).
- **Constaté pour le chatbot** : recherche documentaire par mots-clés (aucun embedding), `llama3.2` non fine-tuné. RAG sémantique et fine-tuning **non faits** : téléchargements à autoriser. Non commité.

## Chatbot : RAG par embeddings et modèle fine-tuné (2026-12-09)
- **Demande** : un vrai RAG et un modèle de langage réellement fine-tuné.
- **Réalisé** : recherche `bge-m3` (repli mots-clés), `reloop-rag` (Qwen 1,5 B + LoRA, entraîné et converti sur Colab) pour les réponses documentaires, vérification avant affichage. Décision, mesures et limites : [ADR-027](adr/ADR-027-rag-et-fine-tuning.md) ; chiffres : [preuve](evidence/rag-finetuning-20261209.json).
- **Vérifié** ([preuve](evidence/tests-rag-finetuning-20261209.txt)) : unitaires assistant 316 ; questions réelles posées à la pile (réponses sourcées, refus sans source) ; contrôles A10 5/5 ; **48 tests d'intégration du chatbot** ; navigateur (assistant client et remises) 7/7 ; statique, unitaires, contrats et JUnit 13/13 ; dossier régénéré (23 pages).
- **Limites** : mesures automatiques sur données synthétiques ; le modèle récite beaucoup et refuse à tort environ une fois sur cinq (ADR-027). **Non rejoué** : le reste de l'intégration de l'assistant (rapports, réceptions, brouillons), navigateur back-office, données, Kubernetes. Reprise après une pause d'une nuit : le PC avait redémarré, Docker relancé à la main. **Restes** : 1 produit de test. **Non commité.**

## Arborescence : un seul `Backend/` et un seul `Frontend/`, sans doublons (2026-12-09)
- **Demande** : garder le principe `Backend/` (passerelle, données, services) et `Frontend/`, avec les noms de dossiers du cours à l'intérieur, les services innovants dans le même dossier `services/`, et sans redondance, sans casser l'application.
- **Réalisé** : `Backend/{contracts, gateway, services, data, observability, infrastructure}` et `Frontend/{apps, packages}`. `Backend/services/` contient les 10 services (repairs et assistant compris) ; `Backend/data/` regroupe relais, Spark, Airflow, MinIO, générateur, catalogue et base de démonstration ; `docker-compose.yml` reste à la racine. Doublons retirés : module Spring `api-gateway` (et service Compose `api-gateway-spring`, runbook de retour arrière), lanceurs `start-backend`/`start-frontend`/`stop-backend` (remplacés par `scripts/up.py --backend` / `--frontend` / `--down`), dossier `innovations/`, trois README redondants. Le modèle appris de repairs est dans `app/resources/`.
- **Correspondance des chemins** : tableau dans `docs/architecture/structure-des-dossiers.md`. Les entrées plus anciennes de ce fichier et `docs/evidence/` gardent les anciens chemins (état au moment de l'exécution).
- **Sauvegarde avant l'opération** : archive zip hors dépôt ; l'historique Git conserve le code de l'ancienne passerelle Spring.

## Frontend rangé comme le dépôt de référence (2026-12-09)
- **Demande** : même forme que `amlmbr/GestionSurveillance` (`src/` : axiosapi, components, contexte, homeui, loginui, pages, services) pour la boutique et le back-office, adaptée à React Native multiplateforme.
- **Réalisé** : dans `Frontend/apps/{customer,admin}`, `app/` ne garde que les routes Expo Router (une ligne chacune) ; `src/` est découpé en `api/` (configuration et client d'API), `components/`, `contexte/`, `homeui/`, `loginui/`, `pages/` et `services/` (requêtes et logique testée). 65 fichiers déplacés avec `git mv`, imports recalculés par script ; aucune ligne de comportement modifiée. Description dans `Frontend/README.md`.
- **Vérifié** : types TypeScript des deux applications, tests JavaScript, export web (Metro) des deux applications ; navigateur : voir l'entrée suivante.

## Campagne complète après le rangement (2026-12-09)
- **Vérifié** ([preuve](evidence/tests-plateforme-complete-20261209.txt)) : statique, unitaires, JUnit, contrats 53 ; intégration db, services 388, réparations 74, assistant 116 ; données 39/39 ; navigateur 187/187 (deux fois) ; Kubernetes 15/15 sur un cluster à 3 nœuds ; Airflow (supervision verte, contrôle de contrat rouge comme prévu) ; Prometheus 15/15 cibles ; images de tous les Dockerfile.
- **Nettoyage** : 7 commandes de test restantes (1302 à 1308) et 7 produits d'essai supprimés avec l'accord de l'utilisateur ; les 6 tests qui échouaient passent.
- **Modèle** : deuxième entraînement installé (`reloop-rag`), la première version reste sous `reloop-rag-v1` ; résultats presque identiques, voir ADR-027.
- **Non vérifié** : exécution sur Android, iOS et tablette réelle (paquets compilés seulement) ; paiement réel (le service est simulé).

## Essai sur Android (2026-12-09)
- **Réalisé** : boutique lancée dans l'émulateur Android (Expo Go 58.0.6) contre la pile réelle ; accueil, navigation, catalogue et page de connexion Keycloak vérifiés par captures. Un défaut natif que le web ne montrait pas a été trouvé et corrigé : des rôles d'accessibilité réservés au web (`main`, `navigation`, `group`, `listitem` en `accessibilityRole`) faisaient planter l'application Android ; ils passent par la propriété `role`.
- **Vérifié** : typecheck, 46/46 tests Playwright des écrans concernés.
- **Non vérifié** : connexion et commande sur Android, back-office sur Android, iOS (impossible sous Windows).

## Application Android compilée et essayée (2026-12-09)
- **Réalisé** : build debug d'Android (`expo run:android`) installé dans l'émulateur ; connexion Keycloak de bout en bout avec le compte de démonstration ; catalogue (47 références) et assistant (commandes livrées avec leur ticket) lus depuis la pile réelle. Preuve : `docs/evidence/tests-plateforme-complete-20261209.txt`.
- **Contournements Windows (hors dépôt)** : chemins courts (copie sous `D:
l`), ninja 1.13 à la place de celui du SDK, certificats Windows pour Java.
- **Non vérifié** : passage et annulation d'une commande sur Android, back-office sur Android, iOS (impossible sous Windows).

## Photos, film et parcours complet sur Android (2026-12-09)
- **Demande** : photos et film absents sur mobile ; vérifier le parcours multiplateforme (assistant authentifié, commande, suivi, back-office).
- **Réalisé** : photos natives (`packages/ui/src/photo.tsx`, JPEG lus à `EXPO_PUBLIC_MEDIA_URL`) et film natif avec `expo-video` (`apps/customer/src/homeui/HomeVideo.tsx`).
- **Vérifié** (voir `docs/evidence/tests-plateforme-complete-20261209.txt`) : sur Android, photos, film qui joue, commande payée avec ticket, assistant qui répond sur la commande de l'utilisateur connecté, passage en préparation par le back-office web visible sur le téléphone, annulation avec motif et remboursement simulé ; traces supprimées. Régression finale : statique, unitaires, contrats, navigateur 187/187.
- **Non vérifié** : back-office sur Android, iOS, tablette réelle ; paiement réel (service simulé).

## Paiement par page hébergée Stripe (mode test) (2026-12-09)
- **Demande** : un système de paiement proche du réel, valable sur web, Android et iOS (React Native). Choix de l'utilisateur : Stripe en mode test.
- **Réalisé** : `payment-service` (fournisseur `simulated` ou `stripe`, migration V3, client Stripe, session Checkout, relecture, remboursement, webhook signé), `orders-service` (`payment-session`, `payment-check`), contrat OpenAPI, application (« Payer maintenant », page de retour, lien profond), faux serveur local `scripts/stripe_stub.py`. Décision : `docs/adr/ADR-030-paiement-stripe-mode-test.md` ; mise en route : `docs/runbooks/paiement-stripe-test.md`.
- **Vérifié** : JUnit (11 tests), intégration 10/10 contre le faux serveur, navigateur 2/2, Android : commande payée par la page de paiement dans Chrome puis retour dans l'application. Paiement simulé inchangé : payment 17/17 (avec livraison).
- **Non vérifié** : le vrai Stripe (il faut les clés de test de l'utilisateur) ; iOS.

## Front-office : React Native pur, sans fichier réservé au web (2026-12-09)
- **Demande** : « tout ce qui est dans le frontend, c'est React Native, pas React JS ». Supprimés : `photo.web.tsx`, `effects.web.tsx`, `HomeVideo.web.tsx` (balises HTML, CSS injecté). Un seul code pour Android, iOS et web.
- **Réalisé** : `ProductPhoto` (Image RN, variante JPEG choisie selon l'écran), effets (`backgroundImage` du cœur de RN pour le dégradé thermique ; stries, trame et reflets en `View`), film d'accueil (expo-video partout ; WebM de secours sur le web seulement). Aucun module natif ajouté (le client Android existant suffit).
- **Vérifié** : typecheck, e2e web photos / film / fiche produit (voir les chiffres de la régression ci-dessous), Android (émulateur) : dégradé, verre strié, trame, photos, affiche et bouton de lecture de la page d'accueil.
- **Perdu volontairement** (tableau des écarts) : variantes AVIF/WebP et chargement différé des photos (le web charge un JPEG), sous-titres incrustés du film (remplacés par la transcription affichée sous le film), flou d'arrière-plan du verre, trame fine de 24 px, repli automatique du navigateur en contraste forcé, fermeture du film par Échap.

## Bouton rond de l'assistant et régression (2026-12-10)
- Téléphone : l'assistant devient une pastille ronde avec icône (sur Android, `position: fixed` n'existe pas : l'ancien bouton s'étirait sur toute la largeur) ; tablette et bureau : icône + « Assistant ».
- Régression complète sur la pile réelle : preuves dans `docs/evidence/regression-react-native-pur-20261210.txt` (services 394, repairs 74, assistant 116, auth 77, data 39, db 143, navigateur 186/187 puis corrigé).
- Guide détaillé de toutes les fonctionnalités, services et interfaces : `docs/guide-fonctionnalites-et-interfaces.md`.

## Livraison, livreurs et affectation — backend (2026-12-10)
- Réalisé et vérifié : migration orders V4, machine à états, livreurs (rôle `courier`, profil rapproché de l'identité), affectation concurrente sûre, tentatives / incidents / retours, quantités, rejeu par clé, proposition expliquée, API `/v1/deliveries` et `/v1/couriers`, contrat OpenAPI, tests (JUnit 10, intégration 11 + 3 simultanés, contrats 53). Décision : `docs/adr/ADR-031-livraison-livreurs-et-affectation.md`. Inventaire : `docs/inventaire-etat-initial-20261210.md`.
- Non fait à ce stade : interfaces (Livraisons du back-office, suivi client enrichi, espace livreur), événements Kafka de livraison, remise en stock d'un retour.

## Livraison : interfaces (2026-12-10)
- Réalisé et vérifié : rubrique **Livraisons** du back-office (compteurs réels par état, recherche et filtres par l'API, liste, détail avec historique, sélection du livreur, proposition expliquée, affectation / réaffectation / retrait avec motif, retours), **espace livreur** (téléphone : mes missions, disponibilité, prise en charge, début, confirmation, incident avec nouvelle tentative, historique), suivi **client** enrichi (prête, affectée sans identité du livreur, en livraison, tentative échouée avec son type, retour). React Native pur. Droits : `docs/architecture/matrice-roles-et-actions.md`.
- Tests : e2e navigateur `admin-deliveries.spec.ts` (2) et `customer-delivery.spec.ts` (3, dont le suivi client), tests unitaires des règles d'affichage (37 au total côté back-office). Android natif de l'espace livreur : **non exécuté** (client `reloop-admin-mobile` préparé dans le realm, aucun build de l'application d'administration).

## Réparations : besoin complété et couverture par pièce (2026-12-10)
- Réalisé : migration repairs V3 et stock V4, correspondance et acceptation **par besoin**, quantité, urgence, échéance, documents (références), contrat OpenAPI, formulaire client (étape « Détails »), détail client (pièces, couverture, étapes), atelier (priorité, filtres, couverture). Décision : `docs/adr/ADR-032-besoin-de-reparation-et-couverture-par-piece.md`.
- Vérifié : unitaires repairs-service 103, intégration `test_repair_needs.py` 7/7 et `test_units.py` ; non-régression repairs en cours (voir la preuve de régression finale). Non fait : responsable d'atelier, téléversement de fichiers, budget global du dossier.

## Centre d'alertes et e-mails d'équipe (2026-12-10)
- Réalisé : incidents d'alerte dérivés par la base (condition ≠ traitement), traitement humain tracé, droits par rôle et par type, dérogation visible, abonnements d'équipe, file de notifications (outbox) et worker, Mailpit (capture SMTP), écran Alertes du back-office, contrat OpenAPI. Décision : `docs/adr/ADR-033-centre-d-alertes-et-notifications.md`.
- Non fait : job Flink, architecture Lambda, moteur de la règle de saturation, transport SMTP réel, escalade.

## Job Flink des alertes de stock et contrat de consolidation Lambda (2026-12-10)
- Réalisé : job Flink 1.20.2 (Java, image épinglée par condensat) pour la règle de stock bas, en mode shadow ; propriété d'une règle par moteur routée PAR LA BASE (`write_alert`, `alert_rule_engines`, bascule auditée) ; couche batch `spark-snapshot` (instantané des niveaux de stock depuis `curated`, offsets de coupure) ; Flink repart exactement de ces offsets et refuse de démarrer sans instantané. Décision : `docs/adr/ADR-034-architecture-lambda-flink-et-consolidation.md` ; exploitation : `docs/runbooks/flink-alertes.md`.
- Mesuré : Flink = recalcul indépendant (4 994 clés, sévérités comprises) ; 4 993 / 4 994 clés d'accord avec la règle appliquée au stock de Spark (l'écart restant est un `event_id` réutilisé par le générateur de test) ; ouverture d'alerte 0,5 s (Flink) contre 20,9 s (Spark). Un premier essai sans instantané donnait 3 228 alertes absentes (Kafka ne garde que 7 jours).
- Un test de sécurité a révélé et fait corriger une faille : le rôle des moteurs pouvait modifier la propriété des règles par un UPDATE (droits par défaut du schéma).
- Non fait : les règles de fenêtre (paiements, pic de commandes) restent sur Spark ; saturation d'entrepôt sans producteur ; points de contrôle hors volume local ; aucune bascule définitive de propriété.

## Rapport hebdomadaire du chiffre d'affaires (2026-12-10)
- Réalisé : DAG Airflow (lundi 08:00 Europe/Paris, période = semaine civile terminée, distincte de l'intervalle d'Airflow), vrai calcul Spark sur `curated` (version figée), contrôles, exports PDF/CSV/XLSX relus, révisions numérotées sans doublon, notification unique par révision et destinataire, API analytique, relance autorisée (administration) via une demande relevée par un DAG, onglet « Chiffre d'affaires hebdomadaire » de l'écran Rapports. Décision : `docs/adr/ADR-035-rapport-hebdomadaire-du-chiffre-d-affaires.md` ; exploitation : `docs/runbooks/rapport-hebdomadaire.md`.
- Mesuré : recalcul indépendant en Python pur = rapport Spark (semaines du 16 et du 23 novembre) ; un défaut réel trouvé et corrigé (numéros de commande réutilisés après remise à zéro de la base : 475 sur 1 119) ; calcul Spark environ 60 à 70 s.
- Non fait : ventilation par secteur ou catégorie (absente des événements), indicateur de livraison (aucun événement), transport e-mail réel, marqueur des commandes de test via l'API réelle.

## Bilan du chantier livraison, alertes, Lambda, Flink et reporting (2026-12-10)
- Résultats exacts, écarts, limites et commandes de rejeu : `docs/matrice-finale-lambda-alertes-reporting.md` (code testé `660ebc5` + correctifs `6267af5`). Matrice des 5V mesurée : `docs/architecture/matrice-5v.md`.
- Non fait à cette date (repris dans la section suivante) : déplacement du disque de Docker vers D:, saturation d'entrepôt, observabilité d'Airflow et du worker, séparation des alertes métier et techniques. Toujours non fait : transport SMTP réel, vérification sur Android natif des nouveaux écrans.

## Compléments du chantier : saturation, observabilité, propriété des règles, pannes (2026-12-11)
- **Disque Docker déplacé vers D:** (fait le 2026-12-10, preuves avant/après et 144 tests `db` : `docs/evidence/docker-deplacement-disque-20261210.md`).
- **Saturation d'entrepôt** (ADR-036, migration analytics V7) : strictement au-dessus de 90 % ; capacité et occupation publiées par le stock-service dans l'événement ; `test_warehouse_saturation` (4), unitaires (22).
- **Observabilité** (ADR-037) : mesures du worker (port 9110), StatsD d'Airflow converti pour Prometheus (image épinglée), règles Grafana `kind=technical` routées par équipe vers le serveur de capture, tableau « Exploitation » ; alertes métier et techniques séparées ; `test_technical_alerts` (panne réelle du worker).
- **Lambda** (ADR-034 amendé) : trois rôles du batch ; **propriété explicite de chaque règle** (migration V8, table `alert_rule_ownership`, garde dans `set_alert_rule_engine`) ; **`LOW_STOCK` basculé vers Flink** ; reprise du JobManager depuis le point de contrôle (`start-job.sh`) après mesure d'un rejeu coûteux (134 incidents et 276 notifications en double) ; consolidation du stock dans `spark-batch` ; `test_rule_ownership` (4), `test_flink_resilience` (1), `test_lambda_consolidation` (2).
- **Scénarios de panne** : JobManager tué, worker arrêté, correction tardive de bout en bout (jeu de données isolé), échec réel d'export dans Airflow (`test_weekly_report_incidents`, 2).
- **Rattachement paiement/commande durable** (ADR-035) : identification par identifiant de corrélation d'abord, règle de date en secours, jamais d'exclusion.
- **Passes** : voir `docs/matrice-finale-lambda-alertes-reporting.md` (anciens échecs, relances ciblées et résultats complets séparés). Commandes de démarrage mises à jour : `docs/runbooks/quickstart.md` et `docs/runbooks/flink-alertes.md` (profils `orchestration` et `flink`).
- **Résultat de référence** : suite `data` complète rejouée sur le code commité : **94 réussis** ; navigateur complet : 193 réussis, 0 échec, 11 ignorés (2 Stripe, 9 assistant sans Llama local).
- **Limites** : voir la section 5 de la matrice (suites `auth`, `repairs`, `assistant` non rejouées dans ce complément ; `services` rejouée : 474 réussis, 10 ignorés).

## Photographies de produits depuis le back-office (2026-12-11)
- **Fonction** : à la création d'un produit, le gestionnaire du catalogue **choisit une image ou laisse vide** (aperçu, type de représentation, description, crédit, licence obligatoires si une image est choisie) ; le détail permet de la retirer. La boutique affiche la même photographie.
- **Stockage** : MinIO, compartiment **`product-images`** avec compte et politique dédiés, **séparé du lac de données** (ADR-038). L'isolation est testée dans les deux sens.
- **Sécurité** : fichier validé puis réencodé en JPEG (EXIF/GPS supprimés), 5 Mo, provenance obligatoire, envoi réservé à `admin` et `catalog_manager`, idempotent. **Exception assumée** : la lecture d'une image est publique (identifiant aléatoire, GET/HEAD, limitée par adresse).
- **Preuves** : catalogue 78 tests unitaires ; contrats 53 ; intégration réelle `test_product_images.py` 15 ; navigateur `admin-product-photo.spec.ts` 6 (+ 7 anciens du tableau produits rejoués) ; captures `docs/evidence/cloture-20261120/captures/produit-creation-photo-*.png`.
- **Non vérifié / limites** : arrêt réel de MinIO non rejoué (503 vérifié en test unitaire et par interception navigateur) ; modification de la photo d'un produit existant non proposée (retrait seulement) ; pas d'envoi depuis l'application mobile.

## Alerte « panier abandonné » (2026-12-12)
- **Demande** : le sujet cite « panier abandonné » parmi les alertes temps réel et la diapositive 3 un producteur de clics ; ReLoop n'avait aucun événement de panier. Décision et limites : ADR-039.
- **Réalisé** : `POST /v1/carts/activity` (orders-service, idempotent, client du jeton, aucun prix) → outbox → Kafka (`cart.updated`) ; règle pure `cart_abandonment.py` évaluée toutes les 30 s par le pipeline ; alerte `CART_ABANDONED` (migration insights V9, propriétaire Spark, équipe ventes) ; la boutique signale chaque changement de panier (regroupé 2 s, silencieux en cas d'échec) ; scénario `carts` du générateur ; type affiché dans le centre d'alertes.
- **Vérifié (pile réelle, révision finale)** : services 521 réussis, 1 échec intermittent (`repairs-service` → inventaire), 10 ignorés (Stripe) ; data 103 réussis, 1 échec de délai (poste en veille, réussi seul en 116 s), 0 ignoré ; base de données 147 ; navigateur 81 réussis, 0 ignoré ; dont `test_cart_activity` 16 (identité, date, accès aux paniers d'autres clients, deux onglets), `test_role_matrix_new_routes` 11, chaîne de données 10 (désordre, retard, doublons, ancienne commande, alerte résolue non rouverte, arrêt brutal du pipeline, cycle de vie complet), migrations base neuve et existante 3. Journaux, classement produit / déploiement / tests : `docs/evidence/panier-abandonne-20261212/README.md`.
- **Défauts trouvés et corrigés pendant la validation** : réécriture de l'alerte à chaque évaluation (occurrences gonflées) ; envoi de photo validé avant authentification ; image de migration périmée au démarrage (le lanceur `scripts/up.py` reconstruit désormais les images à chaque lancement ; `--no-build` pour l'éviter).
- **Non vérifié / limites** : pas de clics bruts ; calcul périodique et non fenêtre de session (sonde Spark dans l'ADR) ; mobile natif non exécuté ; clonage neuf complet non rejoué pour cette révision ; cause exacte de la divergence Flink / Spark observée après mes relances non établie (résolue par démarrage à froid) ; deux tests intermittents sans lien avec le panier ; copie Delta `consumption/alerts` sans ce type ; aucune mesure de charge.

## Diagnostic avant publication : 503, divergences Flink / Spark, panne et reprise (2026-12-13 au 2026-12-15)
- **Demande** : avant toute publication, diagnostiquer le 503 de repairs-service, enquêter sur les divergences Flink / Spark et mesurer le test de panne et de reprise ; rapport complet : `docs/evidence/diagnostic-20261213/README.md`.
- **503 repairs-service → stock-service : anomalie NON RÉSOLUE.** Deux occurrences (2026-12-12, 22:04:28Z et 22:18:25Z), chacune au premier appel après un redémarrage de stock-service par les tests, sans appel compté côté stock ; non reproduit (une quinzaine de redémarrages, attentes, processeur saturé). Seule l'instrumentation a été ajoutée (corrélation propagée, journaux gRPC des deux côtés, évaluations lentes du panier). Aucun délai ni nouvel essai modifié. Les passes vertes ne la corrigent pas.
- **Divergences Flink / Spark** : mécanisme reproduit sans redémarrage (copie fantôme du propriétaire non tenue à jour dans `alerts_shadow`, 22 clés sur 5 753 refusant l'aller-retour) et corrigé par la migration V10 (ADR-034, runbook). **Les clés de l'incident initial n'ont pas été conservées** : la reproduction explique des désaccords du même type, elle ne prouve pas qu'ils sont identiques. Chiffre de l'incident : 243 clés sur 5 717 (journal brut), non 239.
- **Panne et reprise** : l'échec venait d'une veille du poste (9 h 53) ; phases mesurées séparément (arrêt ≈ 1 s, détection Prometheus ≈ 15 s, alerte Grafana ≈ 50 s, service prêt ≈ 8 s, alerte résolue ≈ 30 s après le démarrage). `wait_until` ne compte pas la veille mais garde ses deux limites (délai strict, crédit plafonné à 14 h).
- **Vérifié (pile réelle)** : db 151 réussis, services 522 réussis (10 ignorés), repairs 81 réussis (révision a2b230d) ; data **116 réussis** en une passe maîtrisée sans veille (révision 2eb6999) ; navigateur ciblé : client 5 réussis, back-office 11 réussis. Trois passes data antérieures ont été invalidées par le poste (deux veilles de 9 h 52 et 10 h 32, un arrêt brutal), leurs journaux sont conservés.
- **Non vérifié / limites** : 503 non résolu ; clés de l'incident initial perdues ; cause de l'erreur réseau orders → payment du 15/12 (réconciliation correcte, un seul paiement) non établie ; cause des deux arrêts brutaux du poste inconnue ; cause du 401 du rapport hebdomadaire du 13/12 non établie (statut non capturé) ; suite navigateur complète non rejouée ; pas de `EXPLAIN`.

## Migration des services Java vers JPA / Hibernate + Lombok (2026-12-15)
- **Demande** : architecture en couches (controller, service interface + Impl, repository JPA, entités, mappers, clients), **comportement conservé** ([ADR-040](adr/ADR-040-couches-jpa-et-lombok.md), [structure-java-jpa.md](architecture/structure-java-jpa.md)).
- **Réalisé (code, branche `refonte-java-jpa` depuis `2e932b3`, 5 commits locaux, rien poussé)** : `reloop-common`, `payment-service`, `stock-service`, `orders-service` ; plus aucun `JdbcClient` ; schéma et migrations Flyway **inchangés**.
- **Vérifié (PostgreSQL jetable, schéma Flyway réel, Hibernate en `validate`)** : JUnit 60 → **103** tests verts (43 d'intégration : réservation concurrente sans survente, idempotence, saga et compensations, annulation remboursée une fois, livraison de bout en bout, outbox dans la transaction) ; contrats `test_layering` 28 verts.
- **Vérifié sur la pile réelle (images JPA depuis `27c221a`)** : `services` **522 réussis / 10 ignorés**, `repairs` **81 réussis** (passes complètes, égales aux références) ; relance ciblée `data` 22 réussis (pas la suite complète).
- **Non vérifié** : suite `data` complète, `db`, `auth`, parcours navigateur, EXPLAIN (détail dans `docs/evidence/migration-jpa-20261215/README.md`) ; le 503 intermittent repairs-service → stock-service reste **non résolu** (instrumentation a2b230d conservée).

## Migration JPA : validation et inspection des requêtes (2026-12-15)
- **Branche de validation** `validation-jpa-20261215` (réunit `structure-backend-frontend-android` `91c33a4` et la migration) ; code figé `4416498` ; images orders `a3011df17a2a`, stock `efda23a7354e`, payment `d42b70d8ef18`.
- **Vérifié sur la pile réelle** : services 522 réussis / 10 ignorés, repairs 81, db 151, auth 77, data complète continue 116, navigateur 211 réussis / 2 ignorés / 1 échec (photo produit). Détail et journaux : `docs/evidence/migration-jpa-20261215/` (README §7, `validation/`).
- **Inspection des requêtes** (pile isolée, données fictives de 60 000 commandes et 500 000 mouvements, avant/après sur le même cliché) : `docs/architecture/inspection-requetes-resultats.md`. Deux N+1 d'origine supprimés (livreurs, réservations), plans de même forme, aucun défaut de migration révélé.
- **Anomalies ouvertes** : 503 intermittent repairs → stock (non résolu) ; échec intermittent de la photo produit (cause non établie ; passe complète et relance ciblée séparées).
- **Non fait** : intégration dans `structure-backend-frontend-android` (préparée : `BILAN-INTEGRATION-LOCALE.md`), aucun push.

## Recette des interfaces et des assistants (2026-12-16)

**Fait** (branche `recette-anomalies-20261216`, dernier commit de code `092a878`, non poussée) : instructions versionnées, règle de langue et garde-fou, règle du plan d'achats ; procédures en français et en anglais présentées depuis le corpus, demandes mixtes ; guide en anglais ; tableau de bord « Mon espace » ; test d'isolation entre clients précisé ; atténuation du 503 ; photo de produit et alerte « panier abandonné » expliquées et corrigées.

**Vérifié sur `092a878`** : navigateur complet 218 réussis, 2 ignorés ; intégration assistant 142/142 ; recette réelle 27/27. Les autres suites backend datent de révisions antérieures.

**Ouvert** : 503 repairs vers stock (atténué) ; ancien échec d'isolation inexpliqué ; documents voisins présentés pour des questions non couvertes ; traduction anglaise non relue ; valeurs factices `FOUNDRY_*` générées par `setup.py`.

Résultats exacts et limites : [bilan technique](evidence/recette-interfaces-et-assistants/bilan-technique.md), [front-office](evidence/recette-interfaces-et-assistants/rapport-front-office.md), [back-office](evidence/recette-interfaces-et-assistants/rapport-back-office.md).

Clôture : [matrice des exigences](evidence/recette-interfaces-et-assistants/matrice-exigences.md), [audit des images](evidence/recette-interfaces-et-assistants/audit-images.md) (4 illustrations inadaptées, non corrigées), [guide de lancement Windows](guide-lancement-windows.md).

## Photos, bibliothèque d'images, multisecteur, préparation B2B (2026-12-17)

**Fait** : bibliothèque d'images partagée et trois choix d'image au back-office ; secteurs, catégories et natures en référentiels (ADR-040) ; instructions des assistants et boutique multisectorielles ; 24 photographies ajoutées et associations trompeuses retirées (42 produits actifs sur 49 avec photo) ; schéma B2B préparé (orders V5, V6) sans effet fonctionnel.

**Vérifié** : base 156 ; tests de pile et navigateur ciblés, assistant client 24 ; affichage boutique 47/47. **Non rejoué** : suite navigateur complète, services, data, auth, repairs, Android et iOS. Détail : [rapport](evidence/recette-interfaces-et-assistants/rapport-photos-bibliotheque-multisecteur.md).


## Expérience marketplace, audit du lac et démonstration (2026-12-18)

**Fait** (branche `experience-marketplace-20261217`, rien poussé) : boutique publique FR/EN, compte personnel, suivi avec carte, e-mails de commande (Mailpit), chiffre d'affaires mensuel (commits `6532d51` à `81dd17f`) ; audit du lac (`a1757d4` et le commit suivant) : enveloppe pseudonymisée, comptes S3 séparés, trous d'offsets déclarés, front de progression, conflits d'événements, reprise et publication des rapports par cible, verdict du DagRun ; sauvegarde et restauration isolée du lac (`scripts/lake_backup_restore.py`) ; mise à l'échelle (`REPLICAS`, test Black Friday, `max_connections` 400) ; README racine, identifiants de démonstration dans un fichier local ignoré par git, contrôle de santé (`scripts/health_check.py`).

**Vérifié** : base 157/157 ; services ciblés 436 réussis ; données 129 réussis + 2 échecs expliqués (l'un corrigé et rejoué, l'autre intermittent connu) ; Airflow 68 unitaires, 4 DAG verts, 0 erreur d'import ; sauvegarde 9 Go en 725 s, restauration 346 s, 34 vérifications ; mise à l'échelle 3/3 et Black Friday ×3.

**Ouvert** : anciennes données du lac en clair (non réécrites), RPO d'au moins 12 min, aucune copie hors machine, pas d'essai d'expiration Kafka ni de reset, 503 repairs → stock, `PAYMENT_PENDING` intermittent (cause non établie), conteneur de migration périmé après reconstruction, e-mail réel non testé, copie de publication en retard.

Détail : [bilan final de l'audit du lac](evidence/audit-lac-20261218/bilan-final.md), [mesures](evidence/), [scalabilité](scalabilite.md).

## Réparateurs partenaires, supervision des communications, corrections d'anomalies (2026-12-18, suite)

**Fait** : annuaire de réparateurs partenaires par secteur et catégorie, rapprochement expliqué avec un dossier, contact (e-mail capté), suivi jusqu'à la fin, côté back-office et boutique ([ADR-044](adr/ADR-044-reparateurs-partenaires-et-suivi.md)) ; secteurs `RAIL` et `MARITIME` ; tableau Grafana « Communications entre services et assistant » (appels, échecs, durée, disjoncteurs, requêtes par service, questions et réponses de l'assistant), assistant collecté par Prometheus, alerte « Communications entre services en échec » ; logo ReLoop dans l'onglet du navigateur ; correction de la reprise après connexion coupée vers le paiement (orders-service) et rejeu unique des lectures gRPC vers le stock (repairs-service) ; scénarios de démonstration par rôle et questions de l'assistant.

**Vérifié** : JUnit orders (5 tests de reprise), repairs unit 126 et gRPC 19, assistant 447, contrat 66, base 157, intégration réparateurs 7, navigateur réparateurs 6.

**Non fait** : réécriture des anciennes données du lac (risque : le flux lit `curated` en continu, une réécriture casserait sa reprise ; à faire en fenêtre de maintenance selon `docs/runbooks-lac.md`, section 7).
