# ReLoop Market : plateforme de réemploi de pièces pour équipements embarqués et professionnels

**ReLoop Market** est une plateforme qui permet de **vendre des pièces de réemploi contrôlées** et de **gérer les réparations** d'équipements techniques : une boutique pour les clients, un back-office pour l'atelier, des services innovants (suivi d'exemplaires, rapprochement automatique pièce ↔ demande, plan d'achats, prévision, assistant interne) et une plateforme de données temps réel.

ReLoop Market accueille des **pièces, moteurs, équipements et matériels** de réemploi ou reconditionnés dans **plusieurs secteurs**, avec **priorité à l'automobile et à l'aéronautique**, sans exclure les autres (voir [Secteurs visés](#secteurs-visés) et [positionnement et B2B](docs/architecture/positionnement-et-b2b.md)).

## Table des matières
1. [Objectifs](#objectifs)
2. [Architecture du projet](#architecture-du-projet)
3. [Structure du dépôt](#structure-du-dépôt)
4. [Fonctionnalités principales](#fonctionnalités-principales)
5. [Fonctionnalités innovantes (A1 à A10)](#fonctionnalités-innovantes-a1-à-a10)
6. [Secteurs visés](#secteurs-visés)
7. [Technologies utilisées](#technologies-utilisées)
8. [Configuration et installation, pas à pas](#configuration-et-installation-pas-à-pas)
9. [Lancer le projet](#lancer-le-projet)
10. [Adresses et comptes de démonstration](#adresses-et-comptes-de-démonstration)
11. [Variables d'environnement](#variables-denvironnement)
12. [Tests](#tests)
13. [Dépannage](#dépannage)
14. [Environnement et conventions techniques](#environnement-et-conventions-techniques)
15. [Documentation](#documentation)
16. [Contribution, provenance et licences](#contribution-provenance-et-licences)

## Objectifs
- Vendre des pièces de réemploi **contrôlées** (état, compatibilité, traçabilité de chaque exemplaire).
- Gérer le cycle **demande de réparation → pièce proposée → réservation → installation**, avec validation du client avant toute réservation.
- Donner à l'atelier des outils d'aide à la décision : plan d'achats sous budget, prévision de la demande, recommandations expliquées, assistant interne.
- Suivre l'activité **en temps réel** (commandes, stock, alertes) grâce à un pipeline d'événements.
- Appliquer les bonnes pratiques d'architecture : microservices, API contractuelles, sécurité par jetons, idempotence, observabilité, tests automatisés.

## Architecture du projet

```
 Navigateur
 ┌───────────────────────────────┐
 │ Frontend/                     │        ┌────────────────────┐
 │  Boutique client   :8081      │───────▶│ Keycloak  :18080   │  connexion (OIDC + PKCE) → jeton JWT
 │  Back-office       :8082      │        └────────────────────┘
 └───────────────┬───────────────┘
                 │  REST + GraphQL, jeton JWT dans chaque requête
                 ▼
 ┌───────────────────────────────────────────────────────────────┐
 │ gateway (NGINX)  :18081   (porte d'entrée unique)     │
 │ jeton vérifié (gateway-auth-service) · limite · route         │
 └──┬───────────┬───────────┬──────────┬──────────┬───────────┬───┘
    ▼           ▼           ▼          ▼          ▼           ▼
 orders      inventory   payment    catalog    insights   ┌── services ──┐
 commandes   stock +     paiement   catalogue  indicateurs │ repairs-service  A1–A5, │
 + Saga      exemplaires simulé     (GraphQL)  + alertes   │  A8 (réparations,       │
 (Java)      (Java)      (Java)     (Python)   (Python)    │  plan d'achats, prévis.)│
    │           │           │          │          ▲        │ assistant-service A6,A9 │
    └─────┬─────┴───────────┘          │          │        │  (assistant, brouillons)│
          ▼                            ▼          │        └─────────────────────────┘
    PostgreSQL (un schéma par service)  MongoDB   │
          │                                       │
          │ « outbox » : chaque service note ses événements dans sa base
          ▼                                       │
    outbox-relay → Kafka → Spark (Delta sur MinIO) → schéma analytics ┘
```

**Comment une requête circule (exemple : un client passe commande).**
1. Le client se connecte via **Keycloak** et reçoit un **jeton JWT** (prouve qui il est et ce qu'il a le droit de faire).
2. La boutique envoie `POST /v1/orders` à la **passerelle** avec ce jeton. La passerelle vérifie le jeton, applique la limite d'appels, puis transmet à `orders-service`.
3. `orders-service` démarre une **Saga** : il demande à `stock-service` de **réserver** le stock, puis à `payment-service` de **payer** (simulé). Si le paiement échoue, il **annule** la réservation (compensation).
4. Chaque étape écrit un **événement** dans une table « outbox » (même transaction que la donnée). `outbox-relay` le publie dans **Kafka**, **Spark** le valide et le dédoublonne, et le résultat alimente le tableau de bord du back-office (via `insights-service`).

**Règles d'or :** un service ne lit jamais la base d'un autre (il appelle son API) ; le jeton de l'utilisateur est revalidé par **chaque** service ; aucun secret dans Git.

Tableau détaillé des appels entre services : [docs/architecture/services-overview.md](docs/architecture/services-overview.md).

## Structure du dépôt

```
reloop-market/
├── Backend/                          Tout ce qui tourne côté serveur
│   ├── contracts/                    contrats : OpenAPI (REST), GraphQL, gRPC, enveloppe d'événement
│   ├── gateway/                      API Gateway NGINX (routes, limitation d'appels, CORS) : point d'entrée public unique
│   ├── services/                     TOUS les services, de base et innovants
│   │   ├── orders-service/           commandes, Saga, annulation, ticket de livraison (Java)
│   │   ├── stock-service/            stock, réservations, exemplaires traçables (Java)
│   │   ├── payment-service/          paiement et remboursement simulés (Java)
│   │   ├── catalog-service/          catalogue GraphQL (Python, FastAPI)
│   │   ├── auth-service/             connexion, jetons et rôles : façade devant Keycloak (Python)
│   │   ├── gateway-auth-service/     validateur JWT interne appelé par NGINX (Python)
│   │   ├── insights-service/         indicateurs et alertes (Python)
│   │   ├── repairs-service/          innovation : A1 réparations · A3 rapprochement · A4 recommandations · A5 plan d'achats · A8 prévision
│   │   ├── assistant-service/        innovation : A6 assistant (RAG, outils, droits) · A9 brouillons d'achat approuvables
│   │   ├── reloop-common/            bibliothèque Java partagée (sécurité, idempotence, outbox)
│   │   └── pom.xml · mvnw            construction Maven multi-modules
│   ├── data/                         tout le traitement de données
│   │   ├── outbox-relay/ · streaming/   relais de l'outbox vers Kafka · Spark Structured Streaming + Delta
│   │   ├── airflow/                  orchestration (supervision Kafka et Spark)
│   │   ├── minio/ · event-generator/    lac de données (S3) · générateur d'événements
│   │   ├── catalog/                  catalogue de données
│   │   └── database/                 amorçage PostgreSQL/MongoDB, jeux de données de démonstration
│   ├── observability/                Prometheus, Grafana, OpenTelemetry, Tempo
│   └── infrastructure/               Keycloak (realm, thème), certificats gRPC, k8s/
├── Frontend/                         Tout ce qui tourne dans le navigateur (n'appelle que la gateway)
│   ├── apps/customer/                boutique client (Expo / React Native Web)
│   ├── apps/admin/                   back-office (Expo / React Native Web)
│   ├── packages/                     design-tokens, ui, api-client, auth, shared-types (générés depuis l'OpenAPI)
│   └── start-dev.ps1                 mode développement (rechargement à chaud)
├── docs/                             ADR, schémas, dossier technique, runbooks, preuves, fiches A1…A10, matrices d'exigences
├── ci/                               contrôle exécuté à chaque commit (voir ci/README.md)
├── tests/                            integration · contract · e2e (navigateur, Playwright)
├── scripts/                          outils : up.py (démarrage), setup.py (secrets), k8s.py, tests, recette, sauvegarde
├── docker-compose.yml                tous les conteneurs (profils core, data, observability, batch, orchestration)
├── start-full / start-backend / start-frontend (.ps1 / .sh)   lancent TOUT, le Backend seul, le Frontend seul · stop-all.ps1 / .sh : arrête TOUT (start-all = ancien nom de start-full)
├── package.json · package-lock.json  espace de travail npm (Frontend + tests e2e)
├── .env.example                      modèle de configuration (le vrai `.env` est généré, jamais versionné)
└── README.md
```

### Où est le code qui s'exécute ?
Chaque service est découpé en couches qui portent le même nom partout ; le détail et la liste des fichiers déplacés sont dans [docs/architecture/structure-des-dossiers.md](docs/architecture/structure-des-dossiers.md) (décision : [ADR-012](docs/adr/ADR-012-structure-des-services.md)).

| Besoin | Java (`Backend/services/<service>/src/main/java/com/reloop/<domaine>/`) | Python (`Backend/services/<service>/app/`) |
|---|---|---|
| Une route HTTP / GraphQL | `controller/` | `routers/` (catalogue : `graphql/queries.py`, `mutations.py`) |
| Le format des requêtes et réponses | `dto/` (`…Request`, `…Response`) | `schemas/` |
| Une règle métier | `service/` | `services/` |
| Une requête SQL ou MongoDB | `repository/` | `repositories/` |
| Un appel à un autre service | `client/` | `clients/` |
| Les droits et l'identité | `security/` | `security/` |
| Les réglages et les journaux | `config/` | `core/` |

Quel produit fait quoi (Gateway, moteur GraphQL, versions, preuves) : [docs/architecture/inventaire-technologies.md](docs/architecture/inventaire-technologies.md).

## Fonctionnalités principales
- **Boutique client** : **film de présentation** de 30 s sur l'accueil (lecture à votre initiative, sous-titres, transcription), catalogue (recherche par nom ou référence, catégories, **secteurs**, tri), fiche produit avec compatibilité validée ou documentée, panier, commande idempotente, suivi, compte, **Mes réparations** (demande en 3 étapes : équipement, pièces, détails).
- **Back-office** : vue d'ensemble de l'atelier (indicateurs, période, fraîcheur des données), commandes, **catalogue (tableau Produits : secteur, disponibilité Stock, filtres, détail)**, logistique et exemplaires, réparations, approvisionnements, observabilité, assistant. Les droits dépendent du rôle : `admin`, `sales`, `logistics`, `analyst`, `catalog_manager`.
- **Commande fiable** : Saga (réservation → paiement → compensation), idempotence, circuit breaker ; un paiement dont le résultat est inconnu n'est jamais traité comme un refus.
- **Temps réel** : événements Kafka, Spark, alertes de stock bas, pics de commandes, paiements refusés.
- **Observabilité** : métriques Prometheus, tableaux de bord Grafana, traces distribuées.
- **Interface** : design ivoire/jade, adaptée du téléphone (390 px) au grand écran (1440 px), accessible au clavier. **Thèmes clair et sombre** (bascule soleil/lune dans la barre du haut et sur les pages de connexion de la boutique, du back-office et de Keycloak ; choix mémorisé, suit le système par défaut) ; fond animé et apparition douce des cartes sur les pages de connexion (supprimés si l'utilisateur réduit les animations).

## Fonctionnalités innovantes (A1 à A10)

| ID | Innovation | Où | État vérifié |
|---|---|---|---|
| A1 | Demande de réparation (pièce principale + jusqu'à 3 pièces complémentaires) | `Backend/services/repairs-service` | Vérifié de bout en bout |
| A2 | Traçabilité des exemplaires (réception, contrôle, réservation, installation) | `Backend/services/stock-service` | Vérifié de bout en bout |
| A3 | Rapprochement automatique pièce ↔ demande, expliqué | `Backend/services/repairs-service` | Vérifié (pièce principale) |
| A4 | Recommandations de pièces expliquées (règles) | `Backend/services/repairs-service` | Vérifié (V1 règles) |
| A5 | Plan d'achats sous budget, mono et **multi-pièces** | `Backend/services/repairs-service` | Vérifié de bout en bout |
| A6 | Assistant interne (outils, sources, droits, actions d'interface) | `Backend/services/assistant-service` | Vérifié en local (Llama) ; Foundry bloqué |
| A7 | Extraction de fiches techniques | — | Prévu |
| A8 | Prévision de la demande | `Backend/services/repairs-service` | Vérifié partiellement |
| A9 | Brouillons d'achat approuvables (fournisseur simulé) | `Backend/services/assistant-service` | Vérifié de bout en bout |
| A10 | Fine-tuning | — | Prévu |

Détail, preuves et limites : [docs/innovations/](docs/innovations/README.md) et [docs/evidence/innovations-acceptance/RAPPORT.md](docs/evidence/innovations-acceptance/RAPPORT.md).

## Secteurs visés
Secteurs, catégories et natures de produit sont des **données de référentiel** : un administrateur ajoute un secteur dans les Réglages du back-office, sans redéploiement (ADR-040). Le tableau ci-dessous dit ce qui est **présent dans le jeu de démonstration** ; électroménager, agriculture, construction et « autres secteurs » sont accueillis mais sans référence à ce jour. Aucune compatibilité, certification ni aptitude à l'installation n'est affirmée sans donnée enregistrée.

| Secteur | Exemples de pièces de réemploi (jeu de démonstration) | État |
|---|---|---|
| Machines à café professionnelles | pompes, cartes de commande, sondes, moteurs (30 références) | **catalogue + commandes + stock simulés** depuis l'incrément 1 |
| Embarqué automobile | calculateur moteur (ECU), capteurs ABS, pompe de direction assistée, moteurs d'accessoires (10 références, 4 modèles de véhicule fictifs) | **catalogue + stock chargés** (2026-11-13) |
| Embarqué aéronautique | calculateur FADEC, pompes hydrauliques de commande de vol, capteurs Pitot, servomoteurs de gouverne (10 références, 4 modèles d'appareil fictifs) | **catalogue + stock chargés** (2026-11-13) |

Pour l'automobile et l'aéronautique : `python scripts/run_tests.py`-compatible, réutilise les 5 catégories et le schéma existants (`Backend/data/database/seeds/dataset.py#SECTORS`, fonction `build_extra_sector_products`). Une demande de réparation fonctionne déjà sur ces modèles (ex. « Citadine E-Compact 1 »), avec un rapprochement honnête : **aucun exemplaire n'y est pré-certifié** (comme pour le café, la certification vient des flux réels, pas du jeu de données), donc une demande répond `NO_MATCH` tant qu'aucun exemplaire n'a été reçu puis contrôlé pour ces références. Non fait : simulation de commandes/paiements pour ces secteurs (° volontairement, pour ne rien changer à l'historique café déjà testé), exemplaires certifiés pré-chargés, contrôles qualité spécifiques (traçabilité renforcée aéronautique, numéro de série réglementaire).

Pour des données de démonstration d'un autre secteur : un bloc dans `SECTORS` de `Backend/data/database/seeds/dataset.py`. Limite : l'appariement des réparations ne connaît que les cinq catégories d'origine.

## Technologies utilisées
- **Backend** : API Gateway NGINX 1.28 (Open Source) + validateur JWT FastAPI ; Java 21 + Spring Boot 4 (services de base) ; Python 3.12 + FastAPI + GraphQL (catalogue, insights, innovations) ; Resilience4j ; Flyway.
- **Données** : PostgreSQL 16, MongoDB 7, Apache Kafka 4, Apache Spark 4 + Delta Lake, MinIO.
- **Sécurité** : Keycloak 26 (OIDC, PKCE, rôles, comptes de service).
- **Observabilité** : Prometheus, Grafana, OpenTelemetry, Tempo.
- **IA** : Llama 3.2 local via Ollama (secours) ; Azure AI Foundry prévu (non exécuté).
- **Frontend** : Expo SDK 58, React Native 0.88, React 19, react-native-web, expo-router, TanStack Query, TypeScript.
- **Tests** : pytest, Playwright, node:test.
- **Conteneurs** : Docker Compose.

## Configuration et installation, pas à pas

### Prérequis
| Outil | Version | Pour quoi |
|---|---|---|
| Docker Desktop | à jour, ≥ 8 Go de mémoire alloués | faire tourner le Backend |
| Python | 3.12 | scripts de démarrage, tests |
| Node.js | ≥ 22.13 | applications web |
| Ollama + modèle `llama3.2` | optionnel | assistant (A6) ; sans lui, tout fonctionne sauf la page Assistant (« indisponible ») |
| JDK 21 | optionnel | le projet exige Java 21 ; un JDK local plus ancien (17) ne suffit pas : les builds et tests Java passent par Docker (`python scripts/maven_test.py`) |

### Étape 1 : récupérer le projet
```bash
cd reloop-market
```

### Étape 2 : démarrer Docker Desktop
Attendez que la baleine soit stable (le moteur est « running »).

### Étape 3 : (optionnel) l'assistant
```bash
ollama pull llama3.2
ollama serve
```
Sans cela, tout fonctionne sauf la page **Assistant** (affichée « indisponible »).

### Étape 4 : tout lancer (le plus simple)
**Windows (PowerShell) :**
```powershell
powershell -ExecutionPolicy Bypass -File .\start-full.ps1
```
**Linux / macOS / Git Bash :**
```bash
./start-full.sh
```
Ce script fait tout seul : création du `.env` avec des secrets aléatoires, environnement Python, construction et démarrage des conteneurs, chargement des données de démonstration, export et service des deux applications web.
La première fois, comptez **25 à 40 minutes** (construction des images) ; ensuite 2 à 3 minutes.

## Lancer le projet

| Je veux… | Commande (Windows) | Équivalent Linux/macOS |
|---|---|---|
| **Toute l'application** (Backend complet + Frontend) | `.\start-full.ps1` | `./start-full.sh` |
| **Seulement le Backend** (bases, services, Kafka, Spark, Airflow, Flink, supervision) | `.\start-backend.ps1` | `./start-backend.sh` |
| **Seulement le Frontend** (Backend déjà lancé) | `.\start-frontend.ps1` | `./start-frontend.sh` |
| Frontend en **mode développement** | `.\Frontend\start-dev.ps1` | `npx --workspace @reloop/customer expo start --web --port 8081` |
| Arrêter sans effacer les données | `python scripts/up.py --down` | `python scripts/up.py --down` |
| **Tout arrêter** | `.\stop-all.ps1` | `./stop-all.sh` |

Au premier démarrage, `up.py` charge aussi les données de démonstration et **publie les remises « souvent acheté avec »** (modèle de recommandation ; sans cette étape, la recommandation est vide) ; à relancer à la main si besoin : `python scripts/publish_offers.py`.

Les trois lanceurs appellent `scripts/up.py` (`--all`, `--backend`, `--frontend`, `--down`) ; options transmises, par exemple `--no-seed` (ne recharge pas les données) ou `--no-build` (redémarrage rapide : sinon les images sont reconstruites d'après les sources à chaque lancement, avec cache) ou `--rebuild` (reconstruit sans cache). Le Backend complet demande environ 10 Go de mémoire pour Docker (Flink et Airflow compris). Les données sont conservées à l'arrêt (volumes Docker) ; `docker compose ... down -v` les efface.

**Lancement manuel** (si vous voulez comprendre chaque étape) :
```bash
python scripts/setup.py                       # 1. génère .env (secrets locaux aléatoires)
python -m venv .venv                          # 2. environnement Python
.venv/Scripts/python -m pip install -r Backend/data/database/requirements.txt
npm install                                   # 3. dépendances du Frontend
docker compose --profile core --profile data --profile observability up -d --build   # 4. Backend
.venv/Scripts/python Backend/data/database/seeds/seed.py                                    # 5. données de démonstration
npm run export:web -w @reloop/customer -w @reloop/admin                               # 6. construire le Frontend
npx serve -s Frontend/apps/customer/dist -l 8081                                       #    (terminal 2)
npx serve -s Frontend/apps/admin/dist -l 8082                                          #    (terminal 3)
```

## Adresses et comptes de démonstration

| Service | Adresse |
|---|---|
| **Boutique client** | http://localhost:8081 |
| **Back-office** | http://localhost:8082 |
| API gateway | http://localhost:18081 |
| Keycloak | http://localhost:18080 |
| Connexion par l'API (`auth-service`) | http://localhost:18081/v1/auth/config |
| Grafana · Prometheus | http://localhost:13000 · http://localhost:19090 |
| MinIO (console) · Spark | http://localhost:19001 · http://localhost:14040 |

Comptes : **boutique** `customer.a`, `customer.b` ; **back-office** `admin.demo`, `sales.demo`, `logistics.demo`, `analyst.demo`, `catalog.demo`. Le mot de passe de tous ces comptes est la variable `SEED_USER_PASSWORD` du fichier `.env` (générée sur votre machine, jamais versionnée). Console Keycloak, rôles et jetons : [guide d'auth-service](Backend/services/auth-service/README.md).

## Variables d'environnement
Le fichier `.env` est **généré** par `python scripts/setup.py` à partir de [.env.example](.env.example). Il contient les mots de passe des bases (un par rôle de service), ceux de Keycloak, Grafana et MinIO, et `SEED_USER_PASSWORD`. Variables optionnelles : `AZURE_*`/`FOUNDRY_*` (Azure Foundry, jamais exécuté), `OTEL_ENABLED=true` (traces). **Ne copiez jamais ce fichier dans Git ni dans un message.**

## Tests

| Niveau | Commande | Ce qu'il vérifie |
|---|---|---|
| Statique | `python scripts/run_tests.py --level static` | secrets absents, en-têtes, types TypeScript |
| Unitaires | `python scripts/run_tests.py --level unit` | fonctions pures de chaque service, JavaScript |
| Contrats | `python scripts/run_tests.py --level contract` | OpenAPI, GraphQL, événements |
| Intégration | `python scripts/run_tests.py --level integration` | services et bases réels (Backend lancé) |
| Données | `python scripts/run_tests.py --level data` | Kafka, Spark, Delta, insights, observabilité |
| Navigateur | `python scripts/run_tests.py --level e2e` | parcours réels dans Chromium |
| Recette A1–A10 | `python scripts/acceptance_innovations.py` | scénarios des innovations, preuves dans `docs/evidence/innovations-acceptance/` |

Lancez les niveaux **un par un** (un seul niveau par appel).

**Dépendances des tests** : `start-all` n'installe dans `.venv` que celles des bases. Avant les niveaux `unit`, `contract` et `integration`, installez celles des services :
```bash
.venv/Scripts/pip install -r Backend/services/catalog-service/requirements.txt -r Backend/services/insights-service/requirements.txt -r Backend/services/gateway-auth-service/requirements.txt -r Backend/services/auth-service/requirements.txt -r Backend/services/repairs-service/requirements.txt -r Backend/services/assistant-service/requirements.txt
```
(vérifié le 2026-11-23 sur une copie vierge : sans cela, `tests/integration/auth/test_catalog_graphql.py` échoue avec `No module named 'fastapi'`).

## Contrôle à chaque commit
Le dépôt git est **local** (aucun dépôt distant). Après un `git clone`, activer le hook :
```powershell
git config core.hooksPath ci/hooks
```
Détail : [ci/README.md](ci/README.md).

## Deux instances par service (Compose)
Surcouche pour éprouver les envois simultanés avec deux copies de chaque service ; commandes de démarrage et de retour en tête de [docker-compose.replicas.yml](docker-compose.replicas.yml).

## Kubernetes (registre de services)
Les services applicatifs, PostgreSQL, MongoDB et Keycloak se déploient dans un cluster `kind` local (deux nœuds de travail, deux copies de chaque service), sans la pile Compose en marche ; chaque `Service` Kubernetes porte le même nom que sous Compose.
```powershell
.venv\Scripts\python.exe scripts\k8s.py up
```
Détail et limites : [Backend/infrastructure/k8s/README.md](Backend/infrastructure/k8s/README.md).

## Base de données : où sont les produits ?
Dans la plateforme, **le catalogue est dans MongoDB** (`reloop_catalog`, collection `catalog`, 30 références) : c'est `catalog-service` qui en est propriétaire. **PostgreSQL ne contient pas de table `products`** : ses tables (`orders.order_items`, `inventory.stock`…) ne gardent que le `product_id`, et les services appellent l'API du catalogue pour le reste.
Pour consulter les produits **en SQL** (pgAdmin, par exemple), le script `scripts/load_local_databases.py` ajoute à votre base locale `reloop_market` une **copie de consultation** : `public.products` (30 références) et `public.product_compatibilities` (modèles d'équipement compatibles). Exemple :
```sql
select p.sku, p.name, s.quantity_on_hand
from inventory.stock s join products p using (product_id);
```
Mise à jour de votre base locale (le serveur PostgreSQL local doit tourner ; le mot de passe est lu dans `.local-pg.env` ou demandé) :
```bash
python scripts/load_local_databases.py postgres --port 5432 --user postgres --replace
```

## Dépannage
- **« Docker ne répond pas »** : démarrez Docker Desktop et attendez qu'il soit prêt.
- **Les conteneurs ont disparu après une mise à jour de Docker Desktop** : Settings → General → décochez « Use containerd for pulling and storing images » → Apply & restart. Vos données (volumes) ne sont pas perdues.
- **Port déjà utilisé** (5432, 8081…) : fermez l'application concernée ; le Backend utilise `55432` (PostgreSQL) et `57017` (MongoDB), pas les ports par défaut.
- **L'assistant est « indisponible »** : lancez `ollama serve` et vérifiez `ollama list` (modèle `llama3.2`).
- **La construction Java ou Python échoue avec « PKIX path building failed » / « CERTIFICATE_VERIFY_FAILED »** : un antivirus ou un proxy intercepte le TLS et les conteneurs ne font pas confiance à son autorité. Exportez-la depuis Windows (`python scripts/export_corporate_ca.py --match "<nom de l'autorité>"`) : le fichier `Backend/services/corporate-ca.pem` est ajouté automatiquement au magasin de confiance des constructions Java (jamais versionné).
- **`start-all` échoue à `pip install` ou `npm install` avec « CERTIFICATE_VERIFY_FAILED »** (réseau à interception TLS) : définissez `PIP_CERT` et `NODE_EXTRA_CA_CERTS` vers le fichier de l'autorité exportée (ex. `Backend/services/corporate-ca.pem`) avant de relancer ; ne désactivez jamais la vérification. Le script retourne maintenant un code de sortie non nul en cas d'échec.
- **`ports are not available` / « bind: An attempt was made to access a socket in a way forbidden »** (ex. 57017 MongoDB, 11434 Ollama) : Windows réserve des plages de ports après un redémarrage (`netsh interface ipv4 show excludedportrange protocol=tcp`). Changez le port concerné : `MONGO_PORT` dans `.env` (58017 convient), et pour Ollama `OLLAMA_HOST=127.0.0.1:11600` avant `ollama serve` avec `ASSISTANT_OLLAMA_URL=http://host.docker.internal:11600` dans `.env` (puis `docker compose --profile core up -d --force-recreate assistant-service`).
- **Des tests de la passerelle échouent avec « aucune ligne de journal »** après un redémarrage de Docker Desktop : `docker logs --since` ne renvoie rien pour les conteneurs démarrés avant le redémarrage. Recréez les services sans état (les volumes ne sont pas touchés) : `docker compose --profile core --profile data up -d --force-recreate api-gateway gateway-auth-service orders-service stock-service payment-service catalog-service repairs-service insights-service`.
- **Le pipeline Spark refuse de démarrer (« PSEUDO_KEY absente »)** : la clé de pseudonymisation du lac est générée par `python scripts/setup.py` dans `.env` (jamais versionnée, voir ADR-015) ; ne la changez pas sans reconstruire les zones (`python scripts/migrate_pseudonymisation.py --yes`).
- **Mot de passe de connexion oublié** : `SEED_USER_PASSWORD` dans `.env`.
- **Horloge Windows en retard** (quelques secondes) : certains tests sensibles à l'heure (expiration de jeton, « derniers dossiers ») échouent. Corrigez avec `w32tm /resync` dans une PowerShell administrateur.

## Environnement et conventions techniques
Ces règles étaient auparavant dans des fichiers d'aide propres à un outil de développement ; elles sont reprises ici pour tout contributeur.
- **Secrets** : ne jamais afficher le contenu de `.env`, ni coller un secret dans une réponse, un test, un journal ou un fichier versionné. `.env` est généré (`python scripts/setup.py`) et ignoré par Git ; seul `.env.example` (sans valeur secrète) est versionné.
- **Environnement de référence** : Windows 11 avec Git Bash ou PowerShell et Docker Desktop. Linux et macOS ne sont pas testés (les scripts `.sh` existent mais n'ont pas été exécutés sur ces systèmes).
- **Configurations locales à fournir** : `.env` (généré par `python scripts/setup.py`), éventuellement le PEM d'une autorité d'entreprise, les applications web exportées, `.env.iso`, `.local-pg.env`, Ollama et les clés de test Stripe ne sont **pas versionnés** et ne contiennent aucun secret dans le dépôt : voir [docs/runbooks/configurations-locales.md](docs/runbooks/configurations-locales.md).
- **Java** : Java 21 requis ; construire et tester dans Docker ou avec un JDK 21 (`python scripts/maven_test.py`).
- **Pas de `psql` ni `mongosh` locaux requis** : utiliser les tests Python ou `docker compose exec` (par exemple `docker compose exec -T postgres psql -U postgres -d reloop`).
- **`pip` derrière un proxy ou un antivirus qui intercepte le TLS** : utiliser `--cert <fichier PEM de l'autorité>` (variable `PIP_CERT`), **jamais** `--trusted-host`. Pour les images Docker : `Backend/services/corporate-ca.pem` (ignoré par Git).
- **Documents d'origine du projet** : `Projet_final_Market.docx` et `Market.pptx` (énoncé pédagogique EFREI, non versionnés) ; leurs exigences sont tracées dans [docs/requirements-matrix.md](docs/requirements-matrix.md).
- **Avant de déclarer un incrément terminé** : lancer les tests adaptés, mettre à jour [docs/progress.md](docs/progress.md) et la matrice des exigences, et régénérer le dictionnaire de données (`python scripts/gen_data_dictionary.py`) si une migration a changé.
- **Statuts honnêtes** : *vérifié* (une commande a tourné sur de vrais moteurs, la preuve est citée), *partiel*, *non vérifié*, *non développé*. Un fichier ou un README ne prouve pas une exécution.

## Documentation
- Démarrage détaillé : [docs/runbooks/quickstart.md](docs/runbooks/quickstart.md)
- Architecture et liens entre services : [docs/architecture/services-overview.md](docs/architecture/services-overview.md)
- Conventions du dépôt : [AGENTS.md](AGENTS.md)
- Idempotence de chaque POST : [docs/idempotence.md](docs/idempotence.md)
- Avancement et statuts réels : [docs/progress.md](docs/progress.md) · exigences : [docs/requirements-matrix.md](docs/requirements-matrix.md)
- Services (y compris les innovations) : [Backend/services/README.md](Backend/services/README.md) · Interfaces : [Frontend/README.md](Frontend/README.md) · Données : [Backend/data/README.md](Backend/data/README.md)

## Contribution, provenance et licences
Équipe : à renseigner. Projet réalisé dans le cadre d'un projet EFREI. Encadrement : à renseigner.

- **Provenance du travail** : le code, les tests et la documentation de ce dépôt ont été produits avec l'assistance de **Claude Code** (Anthropic), sous la direction du propriétaire du dépôt. Les commits concernés portent la mention `Co-Authored-By: Claude …` ; l'historique Git est conservé tel quel. Aucun test de détection de contenu généré par IA n'a été réalisé et aucun résultat n'est promis.
- **Fonctionnalités d'IA du produit** : l'assistant interne et l'assistant client (Llama local via Ollama ; Azure Foundry **non configuré**, jamais exécuté), les recommandations et la prévision sont des fonctions de ReLoop et font partie du dépôt, avec leurs limites documentées (`docs/innovations/`).
- **Licences** : aucun fichier `LICENSE` n'a encore été choisi pour le code (par défaut : tous droits réservés tant que le propriétaire n'en publie pas). Les photographies conservent leur licence et leur crédit d'origine (Wikimedia Commons : [docs/assets/README.md](docs/assets/README.md) et `docs/assets/photo-manifest.csv`) ; aucune n'est générée par IA. Les composants tiers (MinIO compilé depuis les sources, Keycloak, Kafka, Spark, Flink, Airflow, NGINX…) gardent leurs licences propres.
- **Contributions** : l'auteur de tous les commits actuels est le propriétaire du dépôt ; aucune contribution d'une autre personne n'est enregistrée.
