# Parcours de démonstration — 10 minutes de présentation

> **Format retenu** : la *fiche épreuve Bloc 1 – EC1* (document officiel) donne **30 minutes** par passage : **10 minutes de présentation**, **15 minutes d'échange** avec le jury, **5 minutes de délibération**. Évaluation **collective avec individualisation de la note**. Le dossier écrit compte pour **40 %**, le passage devant le jury pour **60 %**.
> Le sujet Word (`Projet_final_Market`) parle d'un dossier de **15 à 25 pages** et d'une soutenance de **20 à 30 minutes** : l'écart avec la fiche officielle (30 min dont délibération) n'est pas contradictoire, mais **aucune convocation postérieure n'a été fournie** dans les documents lus. Si une convocation précise un autre format, indiquer sa date ici et ajuster les durées : la répartition ci-dessous se rééquilibre en retirant le bloc 5.
> Plan complet et questions probables : [plan-et-demonstration.md](plan-et-demonstration.md) et [questions-jury.md](questions-jury.md).

## Avant d'entrer dans la salle (une seule fois, à froid)
```bash
python scripts/up.py --backend          # Backend complet : bases, Keycloak, services, passerelle, Kafka, Spark, observabilité
python scripts/up.py --frontend         # boutique http://localhost:8081 et back-office http://localhost:8082
```
Comptes de démonstration : `customer.a` (boutique), `admin.demo`, `logistics.demo`, `sales.demo`, `analyst.demo`, `catalog.demo` (back-office). Le mot de passe est la variable `SEED_USER_PASSWORD` de `.env` : **ne jamais l'afficher à l'écran**. Ollama doit tourner pour l'assistant local (`ollama list` montre `llama3.2`).
Vérification rapide : `docker compose ps` (tout « healthy ») puis `python scripts/run_tests.py --level contract` (55 tests, ≈ 10 s).

## Déroulé minuté et répartition (quatre membres : A, B, C, D)

| Durée | Qui | Compétences | Ce que l'on dit | Ce que l'on montre (preuve) |
|---|---|---|---|---|
| 0:00 – 1:15 | **A** | contexte, C1.4 | (Option : lancer le **film d'accueil de 30 s** — voix française, sous-titres — sur la boutique ; il ne prouve rien techniquement.) ReLoop Market : place de marché B2B de pièces de **réemploi** pour plusieurs secteurs (café professionnel, embarqué automobile, aéronautique) et aide à la réparation. Architecture : Backend (services de base + innovations) et Frontend ; chaque service possède ses données et les autres passent par son API : Commandes orchestre la Saga, Réparations et Catalogue lisent le Stock en **gRPC**. | `README.md` (schéma d'architecture) et `docs/architecture/structure-des-dossiers.md` (où est le code) ; `docker compose ps` |
| 1:15 – 3:00 | **B** | C1.1, C1.2 | **Back-office › Catalogue** : tableau Produits (recherche par référence, filtre **secteur**, disponibilité lue auprès de Stock, détail des compatibilités sourcées). PostgreSQL pour la cohérence (commandes, stock, paiement : un schéma et un rôle par service, contraintes, transaction) ; MongoDB pour le catalogue (attributs différents selon la pièce, index texte). Le lien est `product_id`, vérifié par le code. | `EXPLAIN` avant/après (`docs/evidence/explain-demo-20261103T102038Z.md`) ; requête GraphQL `products(filter:{search:"calculateur"})` dans l'interface du catalogue ; ADR-001 et ADR-002 |
| 3:00 – 5:15 | **C** | C2.1, C1.4 | La **Gateway** est **NGINX** : il fait vérifier le jeton Keycloak (JWKS) par un petit validateur interne (`auth_request`) et limite les appels ; chaque service revérifie. La commande est une **Saga** : réserver, payer, sinon compenser ; idempotence ; circuit breaker. | Appel sans jeton → **401** ; `analyst` qui crée une commande → **403** ; client qui commande → **201** (tests `test_gateway.py`, ou démo curl) ; commande payée puis commande **refusée** (> 200 €) : stock libéré ; `GET /v1/diagnostics` (circuits) |
| 5:15 – 7:45 | **D** | C1.3, C2.2, C2.3, C2.4 | Chaque service écrit ses événements dans une **outbox** ; Kafka (3 partitions) ; Spark Structured Streaming : fenêtres d'une minute, watermark de 10 min, checkpoints ; données rangées en **raw → staging → curated → consumption** (Delta sur MinIO) ; invalides en quarantaine ; compaction pour réduire les petits fichiers. | Back-office → Vue d'ensemble : réception de stock puis **alerte de stock bas** (≈ 21 s mesurés après compaction, voir la preuve ci-contre) ; `docker kill` du conteneur Spark puis reprise sans perte ni doublon ; Grafana (lag, âge du pipeline) ; `docs/evidence/stock-alert-latency.md` (60 s → 21 s après compaction) |
| 7:45 – 9:15 | **A ou B** | innovations | Dossier de réparation **multi-pièces** : correspondance expliquée (aucune réservation sans l'accord de l'utilisateur), plan d'achats sous budget, recommandations, assistant interne avec **les droits de l'utilisateur** (Llama local), brouillon d'achat approuvé par une **autre** personne. | Boutique → « Mes réparations » ; back-office → Approvisionnements ; assistant : « quelles pièces manquent pour mes dossiers ? » |
| 9:15 – 10:00 | **tous** | conclusion honnête | Ce qui est **vérifié** (8 décembre : navigateur 183/183, données 39/39, intégration 764 réussis et 4 échecs dus à une mise en veille du PC, Kubernetes 13/13) et ce qui ne l'est pas : Azure/Foundry **jamais exécuté**, MCP **absent**, CI **jamais lancée sur GitHub**, mobile natif non testé, **pas de haute disponibilité** (deux copies par service dans un cluster local, sur une seule machine, bases en un exemplaire), pseudonymisation et non anonymisation. | `docs/requirements-matrix.md` (statuts) |

Chaque membre répond en priorité sur **ses** compétences pendant les 15 minutes d'échange (la note est individualisée) ; le tableau sert de feuille de route pour les relais.

## Plan de repli si la démonstration en direct échoue
1. Docker ne démarre pas : captures et journaux dans `docs/evidence/` (par exemple `docs/evidence/refonte-structure-20261120/`, `docs/evidence/innovations-acceptance/`, `docs/evidence/themes/`).
2. Un service est lent ou arrêté : `docker compose up -d --no-deps --wait <service>` (le reste de la pile n'est pas touché).
3. L'assistant local ne répond pas : le dire (mode dégradé affiché) et passer au brouillon d'achat par l'API.
4. Ne jamais annoncer comme fait ce qui est « non exécuté » dans [rncp-matrix.md](../rncp-matrix.md).

**Ajout (2026-11-23) — 1 minute sur la refonte visuelle** : ouvrir l'accueil (photo légendée « photo illustrative d'une famille de pièces », film, secteurs avec nombres réels), une carte avec « Photo indisponible », la fiche (crédit, licence, zoom au clavier), puis le tableau Produits. Dire explicitement : photos de niveau famille seulement, 24 références sans photo, mobile natif et lecteur d'écran non testés.

**Mise à jour 2026-11-23** : démarrer `core`, `data` **et** `observability` ; réchauffer Ollama ; scénarios 8 (accueil/photos) et 9 (assistant documentaire) dans `plan-et-demonstration.md` §5. Résultats chiffrés du code final : `docs/evidence/validation-20261123/RAPPORT.md`.

**Mise à jour 2026-12-08** : le cluster Kubernetes ne se montre **pas en direct** dans les 10 minutes (il faut arrêter Compose et plusieurs minutes de démarrage) : montrer `docs/evidence/kubernetes-20261208-trois-noeuds.txt` et ADR-024. Désactiver la mise en veille du PC avant de passer.
