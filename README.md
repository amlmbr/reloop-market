<p align="center">
  <img src="docs/assets/banniere-reloop-market.jpg" alt="ReLoop Market : le réemploi industriel, connecté. Marketplace, réparation, data et IA. EFREI Paris Panthéon-Assas Université" width="100%"/>
</p>

# ReLoop Market

### Plateforme de vente et de réparation de pièces de réemploi pour l'industrie : aéronautique, automobile, ferroviaire, maritime, industrie et maintenance

Projet EFREI, architecture des données et des applications.

<p align="center">
  <img src="docs/assets/interfaces/backoffice-01-admin-vue-d-ensemble.jpg" alt="Back-office : vue d'ensemble de l'atelier" width="48%"/>
  <img src="docs/assets/interfaces/boutique-07-suivi-livreur-en-direct.jpg" alt="Boutique : suivi du livreur en direct" width="48%"/>
</p>

## 1. Le projet en bref

**ReLoop Market** met en relation **ceux qui ont besoin d'une pièce ou d'une réparation** et **ceux qui savent les fournir** : des pièces, moteurs et équipements de **réemploi contrôlés**, et un réseau de **réparateurs partenaires (B2B)**, chacun spécialisé dans un domaine. La plateforme ne se limite pas à un secteur : elle a été conçue pour **l'industrie au sens large**.

| Secteur | Exemples de pièces et d'équipements (jeu de démonstration) |
|---|---|
| **Aéronautique civile** | calculateur de gestion moteur (FADEC), servomoteurs de gouverne, pompes hydrauliques, capteurs de température et de pression, joints haute pression ; modèles BizJet Light L2, Monomoteur Trainer T1, Hélicoptère Utilitaire U3, Turbopropulseur Régional R4 |
| **Automobile** | calculateur de boîte de vitesses, capteurs ABS et de pression des pneus, moteurs de lève-vitre, durites ; modèles Berline H-Drive 4, SUV Crossover X5, Citadine E-Compact 1, Utilitaire U-Van 6 |
| **Ferroviaire · Maritime · Agriculture · Construction · Électroménager** | secteurs du référentiel, avec leurs réparateurs partenaires ; les références s'ajoutent depuis le back-office, sans redéploiement |
| **Industrie et maintenance** | pompes, cartes de commande, sondes et moteurs d'équipements professionnels (27 références) |

**Un parcours typique.** Un atelier aéronautique achète un moteur d'actionneur de volet. La fiche produit lui propose, en plus des **recommandations d'achat** (modèle appris sur des paniers, expliqué), **« Faire réparer ou entretenir »** : les réparateurs partenaires **du bon secteur et disponibles**. S'il dépose une demande de réparation, ReLoop lui propose d'abord les **pièces compatibles en stock**, puis le **personnel contacte un réparateur** (e-mail), enregistre sa réponse et **suit l'intervention jusqu'à la fin**, que le client voit dans son espace. Côté logistique, la commande est livrée par un livreur dont le **déplacement s'affiche en temps réel sur une carte**, avec une arrivée estimée.

### Ce que fait la plateforme
- **Vendre** : catalogue public multi-secteurs (FR/EN), fiche produit avec compatibilités validées, panier, commande fiable (saga), paiement (simulé ou Stripe en mode test), e-mails de confirmation.
- **Livrer** : ticket de livraison, affectation d'un livreur, **suivi sur carte en direct** (destination, position du livreur, trajet restant, arrivée estimée), annulation avec remboursement tant que le colis n'est pas pris.
- **Réparer** : demande par secteur et par catégorie de pièce, rapprochement **expliqué** avec les pièces disponibles, **annuaire de réparateurs partenaires** (secteurs, catégories, disponibilité, charge), contact, suivi jusqu'à la fin.
- **Piloter** : vue d'ensemble (commandes et chiffre d'affaires par jour, 24 h / 7 j / 30 j), alertes de stock, rapports hebdomadaires et mensuels (PDF, XLSX, CSV), logistique, plan d'achats, prévision de la demande.
- **Aider** : **assistants** (client et interne) sur un modèle local, avec outils soumis aux droits de l'utilisateur, historique des conversations.
- **Observer** : métriques, tableaux de bord et alertes techniques par e-mail.

## 2. Aperçu des interfaces

### Boutique (espace client)
| | |
|---|---|
| ![Accueil](docs/assets/interfaces/boutique-01-accueil.jpg) **Accueil** : présentation, secteurs, accès au catalogue | ![Catalogue aéronautique](docs/assets/interfaces/boutique-03-catalogue-aeronautique.jpg) **Catalogue** filtré par secteur et catégorie |
| ![Fiche produit et réparation](docs/assets/interfaces/boutique-04-fiche-produit-et-reparation.jpg) **Fiche produit** : « Faire réparer ou entretenir » (réparateurs du secteur) | ![Demande de réparation](docs/assets/interfaces/boutique-08-demande-reparation-par-secteur.jpg) **Demande de réparation** : secteur, modèle filtré ou équipement libre |
| ![Mon espace](docs/assets/interfaces/boutique-05-mon-espace.jpg) **Mon espace** : à faire, livraison en direct | ![Mes commandes](docs/assets/interfaces/boutique-06-mes-commandes.jpg) **Mes commandes** : liste et annulation avant la prise en charge |
| ![Suivi du livreur](docs/assets/interfaces/boutique-07-suivi-livreur-en-direct.jpg) **Suivi en direct** : « Vous », le livreur, le trajet et l'arrivée estimée | ![Suivi sur téléphone](docs/assets/interfaces/boutique-11-telephone-suivi-livreur.jpg) **Sur téléphone** (390 px) |
| ![Assistant](docs/assets/interfaces/boutique-10-assistant.jpg) **Assistant** : historique, nouvelle conversation, nouvelle fenêtre | |

### Back-office (atelier, logistique, pilotage)
| | |
|---|---|
| ![Vue d'ensemble](docs/assets/interfaces/backoffice-01-admin-vue-d-ensemble.jpg) **Vue d'ensemble** (administrateur) : indicateurs, courbes sur 30 jours, à traiter | ![Commandes](docs/assets/interfaces/backoffice-02-admin-commandes.jpg) **Commandes** |
| ![Catalogue](docs/assets/interfaces/backoffice-03-admin-catalogue.jpg) **Catalogue** : produits, archivage et restauration | ![Livraisons en direct](docs/assets/interfaces/backoffice-04-logistique-livraisons-en-direct.jpg) **Livraisons en direct** (logistique) : livreurs en route, distance, carte |
| ![Stock](docs/assets/interfaces/backoffice-05-logistique-stock.jpg) **Logistique** : stock et entrepôts | ![Réparations](docs/assets/interfaces/backoffice-06-commercial-reparations.jpg) **Réparations** (commercial) : propositions, réparateur partenaire |
| ![Réparateurs](docs/assets/interfaces/backoffice-06b-commercial-reparateurs.jpg) **Réparateurs partenaires** : secteurs, disponibilité, charge | ![Rapports](docs/assets/interfaces/backoffice-07-admin-rapports.jpg) **Rapports** : chiffre d'affaires hebdomadaire et mensuel |
| ![Alertes](docs/assets/interfaces/backoffice-08-admin-alertes.jpg) **Alertes** : stock, entrepôts, paiements | ![Observabilité](docs/assets/interfaces/backoffice-09-admin-observabilite.jpg) **Observabilité** : santé des services et du pipeline |
| ![Assistant](docs/assets/interfaces/backoffice-10-admin-assistant.jpg) **Assistant interne** | ![Analyste](docs/assets/interfaces/backoffice-11-analyste-rapports.jpg) **Analyste** : lecture et rapports |

Espace livreur sur téléphone : ![Espace livreur](docs/assets/interfaces/backoffice-12-livreur-telephone.jpg)

## Sommaire
1. [Le projet en bref](#1-le-projet-en-bref) · 2. [Aperçu des interfaces](#2-aperçu-des-interfaces) · [Démarrage rapide](#démarrage-rapide--tout-lancer-et-se-connecter)
3. [Architecture globale](#3-architecture-globale) · 4. [Architecture data](#4-architecture-de-la-plateforme-de-données) · 5. [Services et pile technologique](#5-les-services-leur-rôle-et-leur-technologie)
6. [REST, GraphQL, gRPC, Kafka](#6-pourquoi-rest-graphql-grpc-et-kafka-ensemble-) · 7. [Méthodes](#7-méthodes-adoptées) · 8. [Sécurité](#8-sécurité-et-rôles) · 9. [Résilience](#9-résilience-et-montée-en-charge) · 10. [Observabilité](#10-observabilité) · 11. [Où trouver quoi](#11-où-trouver-quoi-rapports-et-alertes)
Puis : structure du dépôt, innovations A1 à A10, installation pas à pas, tests, dépannage, documentation.

## Démarrage rapide : tout lancer et se connecter

**Prérequis** : Windows 11, Docker Desktop démarré, Python 3.12, Node 22+, et (pour l'assistant) Ollama sur le port 11434. Aucune autre installation.

**Trois étapes, dans PowerShell, à la racine du dépôt :**
```powershell
python scripts/setup.py          # 1. une seule fois : crée .env avec des mots de passe aléatoires (jamais affichés)
.\start-backend.ps1              # 2. bases, services, Kafka, Spark, Airflow, Grafana… (environ 10 à 20 minutes la première fois)
.\start-frontend.ps1             # 3. boutique et back-office
python scripts/health_check.py   # 4. vérifie que TOUT répond (code de sortie 0 = tout est up)
```
Ou tout d'un coup : `.\start-full.ps1`. Pour tout arrêter : `.\stop-all.ps1` (les données sont conservées).

### Liens directs
| À quoi ça sert | Lien |
|---|---|
| **Boutique client** (catalogue public, commande, suivi du livreur sur carte) | http://localhost:8081 |
| **Back-office** (atelier, logistique, rapports, espace livreur) | http://localhost:8082 |
| **Keycloak** : connexion et administration des comptes et rôles | http://localhost:18080 (administration : http://localhost:18080/admin) |
| **Grafana** : tableaux de bord | http://localhost:13000 |
| **Prometheus** : métriques | http://localhost:19090 |
| **Mailpit** : boîte de test où arrivent les e-mails envoyés aux clients | http://127.0.0.1:18025 |
| Airflow (rapports planifiés) · Flink (alertes de stock) | http://127.0.0.1:18085 · http://127.0.0.1:18082 |
| MinIO (stockage du lac) · Spark | http://localhost:19001 · http://localhost:14040 |
| API (passerelle) | http://localhost:18081 |

### Comptes de démonstration
**Fichier prêt à copier-coller** : `IDENTIFIANTS-DEMO.local.md` (racine) contient, pour chaque rôle, l'identifiant et le mot de passe, plus les adresses et les connexions de Grafana, Keycloak et MinIO. Il est **généré** depuis votre `.env` par `python scripts/write_demo_credentials.py` et **ignoré par git** : il ne sera jamais commité ni publié (les mots de passe sont propres à votre machine).

Le **mot de passe de tous les comptes ci-dessous est la valeur de `SEED_USER_PASSWORD` dans votre fichier `.env`** (il est généré au hasard sur votre machine et n'est volontairement écrit dans aucun fichier du dépôt). Pour le copier sans l'afficher : 
```powershell
((Get-Content .env) -like 'SEED_USER_PASSWORD=*').Split('=',2)[1] | Set-Clipboard    # puis Ctrl+V dans la page de connexion
```
| Rôle (`realm role`) | Identifiant | Application | Ce qu'il peut faire |
|---|---|---|---|
| `customer` | `customer.a`, `customer.b` | boutique | commander, suivre ses commandes et son livreur, réparations, profil |
| `admin` | `admin.demo` | back-office | tout, y compris les rapports de chiffre d'affaires |
| `analyst` | `analyst.demo` | back-office | lecture, tableaux de bord, chiffre d'affaires hebdomadaire et mensuel |
| `logistics` | `logistics.demo` | back-office | stock, commandes, affectation des livraisons |
| `sales` | `sales.demo` | back-office | commandes, réparations, plan d'achats |
| `catalog_manager` | `catalog.demo` | back-office | produits et photos |
| `courier` | `courier.a`, `courier.b` | back-office (espace livreur) | ses livraisons seulement, partage de sa position |
| `service_account` | (comptes techniques) | entre services | jamais utilisé par une personne |

**Administration** : Keycloak → identifiant `kc_admin`, mot de passe `KEYCLOAK_ADMIN_PASSWORD` du `.env` ; Grafana → identifiant `grafana_admin` par défaut, mot de passe `GRAFANA_ADMIN_PASSWORD` du `.env`. Même méthode pour copier (remplacer le nom de la variable). S'inscrire depuis la boutique (« Créer un compte ») crée un client particulier.

### E-mails aux clients
Une commande confirmée et un colis pris en charge envoient un e-mail au client. Ils arrivent dans **Mailpit** (http://127.0.0.1:18025), la boîte de test locale : rien ne sort de votre machine par défaut. Pour recevoir aussi une **copie dans une vraie boîte Gmail** (démonstration) : `powershell -ExecutionPolicy Bypass -File .\scripts\configure_real_email.ps1 -Enable` (vous tapez l'adresse et un « mot de passe d'application » Google, jamais affichés), puis `docker compose --profile core up -d --no-deps orders-service`. Retour : `-Disable`.

### Charge forte (Black Friday)
Par défaut `docker compose -f docker-compose.yml -f docker-compose.replicas.yml --profile core --profile data up -d --wait` lance **2 instances** de chaque service (testé). Pour un pic, mettez **3 instances sur la chaîne d'une commande** (commandes, stock, paiement, catalogue) avec `$env:REPLICAS = 1` puis `--scale orders-service=3 --scale stock-service=3 --scale payment-service=3 --scale catalog-service=3`. **Ne montez pas 4 instances de tous les services sur un portable** : le moteur Docker a saturé lors de l'essai. Détails, limites et test : [docs/scalabilite.md](docs/scalabilite.md).

### Lancer la démonstration complète (PowerShell)
```powershell
.\scripts\demo.ps1          # démarre tout, vérifie, charge des données simulées, lance une livraison en direct, ouvre les pages
.\scripts\panne.ps1 -Liste  # provoquer une panne (spark, airflow, paiement…) : voir docs/pannes-demo.md
```

### Guide de démonstration
[docs/guide-demo.md](docs/guide-demo.md) : comment lancer, quoi montrer pour chaque rôle, où sont les rapports batch et les alertes, état réel du paiement. **Scénarios par rôle** : [docs/scenarios-demo.md](docs/scenarios-demo.md) ; questions pour l'assistant : [QUESTIONS-ASSISTANT-DEMO.txt](QUESTIONS-ASSISTANT-DEMO.txt).

### Vérifier que tout fonctionne
`python scripts/health_check.py` (tout est up ?) · `.venv/Scripts/python scripts/assistant_smoke.py` (les deux assistants répondent-ils ?) · `python scripts/run_tests.py` (suites de tests, voir la section Tests).

## 3. Architecture globale

![Architecture globale](docs/assets/architecture/architecture-globale.png)

L'architecture suit quatre blocs (numérotés sur le schéma) :

1. **Interfaces (React Native / Expo)** : deux applications (boutique client et back-office) écrites **une seule fois** (react-native-web pour le navigateur, même code pour Android et iOS), organisées en trois couches : présentation, composants partagés, accès API. Elles n'appellent **que la passerelle**.
2. **Identité et porte d'entrée** : **Keycloak** authentifie (OIDC Authorization Code + PKCE, rôles) ; l'**API Gateway NGINX** est l'entrée publique unique : routage, limitation d'appels, CORS, et vérification du jeton par `gateway-auth-service` (JWKS) avant de transmettre la requête.
3. **Backend métier** : chaque service garde **ses données et ses droits**. Services **Java / Spring Boot** pour le cœur transactionnel (commandes + saga, stock, paiement), services **Python / FastAPI** pour le catalogue (GraphQL), les réparations, les assistants et les indicateurs. Les services s'appellent par **REST**, **GraphQL** (prix et vendabilité) et **gRPC** (disponibilités, exemplaires, mouvements). Les événements métier partent par une **outbox** vers la plateforme data.
4. **Stockages et observabilité** : **PostgreSQL** (un schéma et un rôle par service), **MongoDB** (catalogue, attributs variables), **MinIO** (photos de produits ; lac de données), métriques, journaux et traces.

### Comment une requête circule (exemple : un client passe commande)
```mermaid
sequenceDiagram
    autonumber
    participant C as Boutique (client)
    participant K as Keycloak
    participant G as Passerelle NGINX
    participant O as orders-service (saga)
    participant CA as catalog-service
    participant S as stock-service
    participant P as payment-service
    participant X as outbox-relay → Kafka
    C->>K: connexion (OIDC + PKCE) → jeton JWT
    C->>G: POST /v1/orders + Idempotency-Key + jeton
    G->>G: jeton valide ? limite d'appels ?
    G->>O: requête transmise
    O->>CA: prix et vendabilité (GraphQL) : le prix vient toujours du serveur
    O->>S: réserver le stock (REST, atomique)
    O->>P: payer (REST, clé d'idempotence)
    alt paiement accepté
        O-->>C: commande PAYÉE
    else paiement refusé
        O->>S: libérer la réservation (compensation)
        O-->>C: paiement refusé, stock remis
    else résultat inconnu (délai, panne)
        O-->>C: « paiement en cours de vérification » ; réconciliation, jamais de double paiement
    end
    O->>X: événements écrits dans l'outbox (même transaction que la donnée)
```

## 4. Architecture de la plateforme de données

![Architecture data](docs/assets/architecture/architecture-data.png)

1. **Sources métier → Kafka → deux moteurs de calcul.** Chaque service écrit ses événements dans une table **outbox** (même transaction que la donnée) ; `outbox-relay` les publie dans **Kafka** (au moins une fois). Deux moteurs lisent le même journal rejouable (conservation 7 jours) : **Spark Structured Streaming** (micro-lots de 5 s : ingestion, validation, dédoublonnage, agrégats) et **Flink** (état et points de reprise : alerte de stock bas). Leurs résultats alimentent le schéma **analytics** de PostgreSQL (vues et alertes), exposé par `insights-service`.
2. **MinIO + Delta Lake : le lac en quatre zones.** `raw` (JSON brut + métadonnées Kafka, accès restreint) → `staging` (typage, validation, **quarantaine** des rejets, pseudonymisation HMAC des identifiants) → `curated` (événements valides, **dédoublonnés par `event_id`**) → `consumption` (ventes, paiements, stock, alertes, quotidien, hebdomadaire). Delta apporte les transactions ACID, le **time travel** (`versionAsOf`) et l'écriture idempotente (`txnAppId`/`txnVersion`).
3. **Couche batch : rapports reproductibles.** **Airflow** planifie (lundi 08:00, Europe/Paris) un job **Spark batch** qui lit une **version figée** de `curated`, calcule chiffre d'affaires, remboursements et rapprochement, et **publie** : PostgreSQL (rapports et fichiers PDF / XLSX / CSV), tables Delta, e-mail. Un rapport invalidé fait échouer l'exécution (jamais « réussi » à tort).

> *Kafka transporte. Spark calcule. Airflow orchestre. MinIO stocke. Delta versionne. Insights expose.*

## 5. Les services, leur rôle et leur technologie

| Service | Technologie | Rôle | Données | README |
|---|---|---|---|---|
| **orders-service** | Java 21, Spring Boot 4, JPA/Hibernate, Flyway, Resilience4j | commandes, **saga**, livraisons, livreurs, suivi, e-mails, annulation | PostgreSQL `orders` | [lien](Backend/services/orders-service/README.md) |
| **stock-service** | Java 21, Spring Boot 4, gRPC | quantités, réservations, mouvements, **exemplaires traçables** | PostgreSQL `inventory` | [lien](Backend/services/stock-service/README.md) |
| **payment-service** | Java 21, Spring Boot 4 | paiements, remboursements, Stripe (mode test) | PostgreSQL `payments` | [lien](Backend/services/payment-service/README.md) |
| **catalog-service** | Python 3.12, FastAPI, Strawberry **GraphQL** | références, compatibilités, photos, référentiels (secteurs…) | MongoDB `reloop_catalog`, MinIO | [lien](Backend/services/catalog-service/README.md) |
| **repairs-service** | Python, FastAPI, gRPC client | demandes de réparation, rapprochement expliqué, **réparateurs partenaires**, recommandations, plan d'achats, prévision | PostgreSQL `repairs` | [lien](Backend/services/repairs-service/README.md) |
| **assistant-service** | Python, FastAPI, Ollama (Llama 3.2) | assistants client et interne, outils sous droits, rapports, brouillons d'achat | PostgreSQL `assistant` | [lien](Backend/services/assistant-service/README.md) |
| **insights-service** | Python, FastAPI, Alembic | tableaux de bord, centre d'alertes, rapports hebdomadaire et mensuel | PostgreSQL `analytics` | [lien](Backend/services/insights-service/README.md) |
| **auth-service** | Python, FastAPI | façade de connexion devant Keycloak | — (Keycloak) | [lien](Backend/services/auth-service/README.md) |
| **gateway-auth-service** | Python, FastAPI | validation des jetons pour NGINX | — | [lien](Backend/services/gateway-auth-service/README.md) |
| **API Gateway** | NGINX 1.28 | entrée unique, routage, limites, CORS | — | [lien](Backend/gateway/README.md) |
| **Plateforme data** | Kafka, Spark 4, Flink, Delta Lake, MinIO, Airflow | événements, lac, alertes, rapports | MinIO, PostgreSQL `analytics` | [lien](Backend/data/README.md) |
| **Observabilité** | Prometheus, Grafana, OpenTelemetry, Tempo | métriques, tableaux de bord, alertes par e-mail | — | [lien](Backend/observability/README.md) |
| **Interfaces** | Expo / React Native Web, TypeScript, TanStack Query | boutique et back-office | — | [lien](Frontend/README.md) |

### Pourquoi cette pile technologique
| Choix | Pourquoi |
|---|---|
| **Microservices, une base par service** | chaque équipe de métier évolue seule ; un service ne lit **jamais** la base d'un autre (il appelle son API) ; une panne reste localisée |
| **Java + Spring Boot pour commandes, stock, paiement** | le cœur transactionnel exige la **cohérence** : transactions ACID (JPA), migrations versionnées (Flyway), typage fort, bibliothèques éprouvées de résilience (Resilience4j) et de sécurité (Spring Security) |
| **Python + FastAPI pour catalogue, réparations, assistants, insights** | développement rapide, écosystème **données / IA / GraphQL**, validation par schémas (Pydantic) ; adapté aux services riches en règles de calcul et à l'intégration d'un modèle de langage |
| **PostgreSQL** | données transactionnelles relationnelles, contraintes, rôles séparés par service (moindre privilège) |
| **MongoDB pour le catalogue** | une pompe, un calculateur avionique et un moteur n'ont **pas les mêmes attributs** : documents à schéma variable, validés par catégorie |
| **Kafka** | journal d'événements **rejouable** : découple les services, permet de recalculer, absorbe les pics |
| **Spark + Delta Lake + MinIO** | micro-lots idempotents, **zones raw → curated** vérifiables, **time travel** pour des rapports reproductibles, stockage objet compatible S3 |
| **Flink** | alertes de stock à **état** (point de reprise), comparable en *shadow* avec Spark |
| **Airflow** | planification, dépendances, reprises et **verdict** explicite des rapports |
| **Keycloak** | identité standard (OIDC, PKCE, rôles) : aucun service ne manipule de mot de passe |
| **NGINX** | passerelle légère et rapide ; la validation du jeton est déléguée à un petit service (`auth_request`) |
| **Expo / React Native Web** | **un seul code** pour le web, Android et iOS ; composants et design partagés entre boutique et back-office |
| **Docker Compose / Kubernetes** | démonstration locale complète d'une commande ; déploiement en cluster (2 réplicas par service) |

## 6. Pourquoi REST, GraphQL, gRPC et Kafka ensemble ?
Chaque protocole est utilisé **là où il est le meilleur**, pas par effet de mode :

| Protocole | Où dans ReLoop | Pourquoi ce choix |
|---|---|---|
| **REST (OpenAPI)** | API publique des commandes, stock, paiement, réparations, alertes, rapports, assistants | standard universel, **contrat d'abord** (`Backend/contracts/openapi`), codes HTTP explicites, outillage (passerelle, quotas, cache), **clé d'idempotence** sur les écritures ; types TypeScript **générés** depuis le contrat |
| **GraphQL** | catalogue (`/v1/catalog/graphql`) | le catalogue a des **attributs variables** par catégorie et des **vues différentes** (carte produit, fiche, tableau d'administration) : le client demande exactement les champs voulus, et la disponibilité, les compatibilités et les photos arrivent **en une requête** (DataLoader pour regrouper les appels de stock) |
| **gRPC** | lecture groupée des **disponibilités** et des **exemplaires certifiés** (jusqu'à 100 produits par appel), **flux** des mouvements de stock (repairs/catalogue → stock) | appels **internes, fréquents et volumineux** : contrat typé (`.proto`), HTTP/2, flux sans pagination, **TLS mutuel** entre services ; un appel remplace une centaine d'appels REST |
| **Événements Kafka** | publication de chaque changement métier (outbox) | **asynchrone** et découplé : la plateforme data n'alourdit jamais une commande, et peut rejouer l'historique |

## 7. Méthodes adoptées
- **Contract-first** : OpenAPI, GraphQL SDL, `.proto` et enveloppe d'événement sont versionnés et **vérifiés par des tests** (le code ne peut pas s'écarter du contrat).
- **Saga d'orchestration** (`orders-service`) : réservation → paiement → **compensation** explicite ; un résultat **inconnu** (délai, panne) n'est jamais traité comme un refus : la commande attend et une **réconciliation** relit le paiement.
- **Outbox transactionnelle** : l'événement est écrit **dans la même transaction** que la donnée, puis publié (au moins une fois) ; les consommateurs **dédoublonnent** par `event_id`.
- **Idempotence partout** : chaque `POST` d'écriture porte une `Idempotency-Key` ; les créations par `PUT` utilisent un identifiant choisi par l'appelant ; rejouer ne crée jamais de doublon.
- **Résilience** : délais bornés, *bulkhead*, **disjoncteur** (Resilience4j), reprise unique et **sûre** (jamais après un délai dépassé), réconciliation.
- **Zéro confiance** : le jeton de l'utilisateur est **revalidé par chaque service** ; les droits sont vérifiés côté serveur, l'interface masque seulement ce qui est interdit ; rôles séparés en base (`*_owner`, `*_svc`).
- **Confidentialité des données** : identifiants clients **pseudonymisés** (HMAC à clé externe) dès la zone `staging` ; la zone `raw` est à accès restreint.
- **Architecture Lambda** : streaming (vue immédiate) + batch (vue reproductible à version figée) réconciliés.
- **Qualité** : pyramide de tests (statique, unitaires, contrats, intégration sur la vraie pile, données, navigateur), exécutée à chaque commit.

## 8. Sécurité et rôles
Connexion par **Keycloak** (realm `reloop`) ; huit rôles : `customer`, `admin`, `analyst`, `logistics`, `sales`, `catalog_manager`, `courier`, `service_account` (comptes techniques entre services). Le tableau des comptes de démonstration est dans le [démarrage rapide](#démarrage-rapide--tout-lancer-et-se-connecter).

## 9. Résilience et montée en charge
- **Pannes** : un service arrêté n'arrête pas la plateforme (voir [docs/pannes-demo.md](docs/pannes-demo.md)) ; `.\scripts\panne.ps1 -Liste` arrête et relance paiement, commandes, Spark, Airflow, Flink, Kafka…, avec l'alerte et l'e-mail attendus.
- **Plusieurs instances** : `docker-compose.replicas.yml` lance 2 instances de chaque service derrière un répartiteur ; 3 instances sur la chaîne d'une commande pour un pic (scénario « Black Friday » testé : aucun survente) : [docs/scalabilite.md](docs/scalabilite.md).
- **Kubernetes** : `Backend/infrastructure/k8s/` déploie 2 réplicas par service dans un cluster `kind` (3 nœuds) ; `hpa.yaml` décrit l'autoscaling de 2 à 10 pods selon le processeur : [README](Backend/infrastructure/k8s/README.md).

## 10. Observabilité
Prometheus collecte **21 cibles** (services Java et Python, passerelle, Kafka, Spark, Flink, Airflow, MinIO, Keycloak, assistant, ressources des conteneurs). Grafana fournit **5 tableaux de bord** et **14 règles d'alerte technique** (envoyées par e-mail à la boîte de capture Mailpit).

| | |
|---|---|
| ![Tableaux de bord](docs/assets/observabilite/grafana-tableaux-de-bord.png) Tableaux de bord | ![Communications](docs/assets/observabilite/grafana-communications-assistant.png) **Communications entre services** et assistant |
| ![Ressources](docs/assets/observabilite/grafana-ressources.png) **Ressources consommées** (processeur, mémoire, réseau, disque par service) | ![Flux de données](docs/assets/observabilite/grafana-flux-de-donnees.png) **Flux de données** (Kafka, Spark, outbox, MinIO) |
| ![Exploitation](docs/assets/observabilite/grafana-exploitation.png) **Exploitation** : worker d'e-mails, Airflow, Flink | ![Prometheus](docs/assets/observabilite/prometheus-cibles.png) **Prometheus** : cibles collectées |

## 11. Où trouver quoi (rapports et alertes)
- **Rapports batch** : back-office → Rapports (hebdomadaire et mensuel, exports PDF / XLSX / CSV) ; exécutions dans Airflow ; stockage PostgreSQL `analytics.weekly_*` et tables Delta `consumption/weekly_revenue*`.
- **Alertes métier** (stock bas, saturation d'entrepôt, paiements refusés…) : back-office → Alertes.
- **Alertes techniques** (service arrêté, retard du flux…) : Grafana → Alerting, e-mail dans Mailpit.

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
├── scripts/                          outils : demo.ps1 (démo complète), panne.ps1 (pannes), up.py, setup.py, health_check.py, données simulées, sauvegarde du lac, tests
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

### Extensions ajoutées au sujet
| Extension | Où | Preuves |
|---|---|---|
| **Réparateurs partenaires (B2B)** par secteur et catégorie, disponibilité, contact, suivi jusqu'à la fin | `repairs-service`, back-office « Réparateurs », fiche produit, suivi client | [ADR-044](docs/adr/ADR-044-reparateurs-partenaires-et-suivi.md) |
| **Suivi du livreur en temps réel** sur carte, phases, arrivée estimée ; tableau « Livraisons en direct » | `orders-service`, boutique, back-office | [ADR-043](docs/adr/ADR-043-emails-clients-suivi-livreur-ca-mensuel.md) |
| **E-mails clients** (commande confirmée, colis pris en charge) et **chiffre d'affaires mensuel** | `orders-service`, `insights-service` | ADR-043 |
| **Boutique publique FR/EN**, profil, menus par rôle | `Frontend/apps/customer` | ADR-041, ADR-042 |
| **Supervision étendue** : communications entre services, assistant, ressources consommées | `Backend/observability` | tableaux Grafana ci-dessus |
| **Durcissement du lac** : pseudonymisation de l'enveloppe, comptes S3 séparés, sauvegarde et restauration | `Backend/data` | [docs/lac-durabilite.md](docs/lac-durabilite.md), [docs/runbooks-lac.md](docs/runbooks-lac.md) |

## Configuration et installation, pas à pas

### Prérequis
| Outil | Version | Pour quoi |
|---|---|---|
| Docker Desktop | à jour, ≥ 8 Go de mémoire alloués | faire tourner le Backend |
| Python | 3.12 | scripts de démarrage, tests |
| Node.js | ≥ 22.13 | applications web |
| Ollama + modèle `llama3.2` | optionnel | assistant (A6) |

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
Dans la plateforme, **le catalogue est dans MongoDB** (`reloop_catalog`, collection `catalog`, 65 références) : c'est `catalog-service` qui en est propriétaire. **PostgreSQL ne contient pas de table `products`** : ses tables (`orders.order_items`, `inventory.stock`…) ne gardent que le `product_id`, et les services appellent l'API du catalogue pour le reste.
Pour consulter les produits **en SQL** (pgAdmin, par exemple), le script `scripts/load_local_databases.py` ajoute à votre base locale `reloop_market` une **copie de consultation** : `public.products` (copie du catalogue) et `public.product_compatibilities` (modèles d'équipement compatibles). Exemple :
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

## Documentation
- **Démonstration** : [docs/guide-demo.md](docs/guide-demo.md) · scénarios par rôle [docs/scenarios-demo.md](docs/scenarios-demo.md) · pannes [docs/pannes-demo.md](docs/pannes-demo.md) · scalabilité [docs/scalabilite.md](docs/scalabilite.md)
- **Décisions d'architecture** : [docs/adr/](docs/adr/) (une décision par fichier, de ADR-001 à ADR-044)
- **Schémas** : [architecture globale](docs/assets/architecture/architecture-globale.png) · [architecture data](docs/assets/architecture/architecture-data.png) · [flux et rapports](docs/architecture/flux-et-rapports.md)
- Démarrage détaillé : [docs/runbooks/quickstart.md](docs/runbooks/quickstart.md)
- Architecture et liens entre services : [docs/architecture/services-overview.md](docs/architecture/services-overview.md)
- Conventions du dépôt : [AGENTS.md](AGENTS.md)
- Idempotence de chaque POST : [docs/idempotence.md](docs/idempotence.md)
- Avancement et statuts réels : [docs/progress.md](docs/progress.md) · exigences : [docs/requirements-matrix.md](docs/requirements-matrix.md)
- Services (y compris les innovations) : [Backend/services/README.md](Backend/services/README.md) · Interfaces : [Frontend/README.md](Frontend/README.md) · Données : [Backend/data/README.md](Backend/data/README.md)

## Équipe
Projet réalisé dans le cadre d'un projet EFREI (architecture des données et des applications). Encadrement : à renseigner.
