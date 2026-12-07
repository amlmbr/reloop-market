# Alerte de stock bas : cause du retard établie, correctif et délais mesurés (2026-11-07)

Scénario : `admin.spec.ts` « alerte de stock bas : un événement publié dans Kafka apparaît dans le tableau de bord (pipeline réel) » — échec reproductible (90 s dépassées). Outil de mesure rejouable : `python scripts/probe_stock_alert.py` (journaux bruts : `stock-alert-probe-before.json`, `stock-alert-probe-after.json`).

## Rectificatif
Mon rapport précédent affirmait qu'une sonde « sans interface » prouvait que l'alerte restait présente 150 s. **C'était faux** : la sonde utilisait le jeton du compte de service, que `GET /v1/alerts` refuse (403) ; elle n'a donc jamais lu d'alerte. La base montrait déjà l'alerte résolue (`alerts.active = false`). La mesure ci-dessous, faite avec le jeton `admin.demo` (réponses 200 vérifiées par la sonde, qui signale tout refus au lieu de l'interpréter comme « absente »), remplace cette conclusion.

## Chronologie mesurée (référence synthétique identifiée, clé Kafka `stock-<id>-1`, secondes depuis la publication)
Avant le correctif — référence **997018**, entrepôt 1 :

| Étape | Stock bas (réception 10 puis réservation 8 : disponible 2 ≤ 5) | Réapprovisionnement (+20) |
|---|---|---|
| Message Kafka | partition 1, offsets 1763 (réception) et **1764** (réservation), event_id `a91b4766-932f-4f99-9017-2175ef9d046a`, 19:16:59.642Z | partition 1, offset **1765**, event_id `60f55591-47d1-4584-9d9a-890fd6e7ea76`, 19:18:03.518Z |
| Publication (flush Kafka) | immédiate (offsets attribués) | immédiate |
| Ingestion brute (`ingest_offsets` > offset) | +10,5 s | +5,8 s |
| Traitement (lot `process` 539 / 540 : `last_event_time` ≥ événement) | +43,1 s | +27,3 s |
| État reconstitué + ligne d'alerte (`alerts.active`) | +60,3 s → `active = true`, WARNING, disponible 2 | +43,5 s → `active = false`, disponible 22 |
| `GET /v1/alerts` (admin.demo) | présente à +60,3 s | absente à +42,3 s |

Journal Spark pendant la mesure : lots de **21 à 42 s** pour une cadence visée de 5 s (« Current batch is falling behind »).

## Cause
- **Pas la publication** : les messages sont acquittés immédiatement, avec partition et offset.
- **Pas la mise à jour de l'état de l'alerte** : la logique (`stock_batch`) est correcte (ouvre à ≤ 5 unités disponibles, ferme au-dessus) ; la base et l'API reflètent l'état dès que le lot l'a calculé (écart base/API < 1,5 s, un cycle d'actualisation de l'API).
- **Le retard de traitement** : chaque micro-batch de 5 s écrit un petit fichier Delta et rien ne les regroupait. `curated` comptait **1 601 fichiers pour 13 Mo** (8 Ko en moyenne), `raw` 2 551, `staging/events_valid` 1 229, `consumption/stock_levels` 687, `consumption/alerts` 729. Or chaque lot relit toute la table : la déduplication par `event_id` (`process_batch`) et la reconstitution des niveaux (`stock_batch`). Mesure isolée (session Spark séparée, 2 cœurs) : jointure de déduplication **24,5 s** et agrégation des niveaux **16,3 s** sur 1 601 fichiers ; **1,1 s** et **0,8 s** après compaction en 1 fichier (915 Ko). Trois étages enchaînés (brut → curated → stock) additionnaient ces durées : 60 s pour ouvrir, 43 s pour résoudre, au-delà des 90 s du test (login et attente de la première alerte compris).
- Aggravant : la dégradation est progressive (chaque exécution de tests ajoute des centaines de fichiers) ; le test avait passé plus tôt dans la journée, quand les tables étaient plus petites.

## Correctif (étape « traitement » : `data-platform/streaming/pipeline.py`)
Compaction automatique des tables Delta (`OPTIMIZE`, sans `VACUUM` : aucune donnée supprimée, la remontée dans le temps reste possible ; commit `dataChange = false`, ignoré par les lecteurs en flux) :
- fil de maintenance toutes les 60 s pour les tables en **ajout seul** (`raw`, `staging`, `curated`) — aucun conflit Delta avec les ajouts ;
- tables mises à jour par `MERGE` (`stock_levels`, `alerts`, `sales_by_minute`, `payments_by_minute`) compactées **dans leur propre lot**, juste après leur MERGE (au plus une fois par minute), pour ne jamais croiser un MERGE ;
- seuil : au moins 20 fichiers ; paramétrable (`COMPACT_MIN_FILES`, `COMPACT_EVERY_SECONDS`) ; un échec de compaction est journalisé sans arrêter le pipeline.
Compaction initiale observée : `staging/events_valid` 1 229 → 1 fichier (38 s), `raw` 2 551 → 4 (30 s), `stock_levels` 687 → 1 (13 s), `alerts` 729 → 1 (10 s), `curated` 1 601 → 1 (34 s).

## Délais après correctif
| Mesure | Ouverture de l'alerte | Résolution après réapprovisionnement |
|---|---|---|
| Sonde (référence 998476, offsets 1738 / 1739) | **21,1 s** (ingestion +6,9 ; traitement +14,9) | **18,6 s** (ingestion +6,7 ; traitement +14,7) |
| Test d'intégration `test_low_stock_alert_cycle_meets_its_latency_budget` | 15,3 s | 19,3 s |
| Avant correctif | 60,3 s | 42,3 s |

Restent 5 à 14 s par étage (déclencheur de 5 s, plusieurs écritures Delta par lot) : le pipeline est encore au-dessus de sa cadence visée de 5 s, mais l'alerte ne dépend plus d'un coût qui croît à chaque exécution.

## Vérifications exécutées
- Scénario navigateur rejoué : `admin.spec.ts` « alerte de stock bas… » → réussi (1,1 min).
- Niveau `data` complet (Kafka, Spark, Delta, insights, observabilité) : **31/31** (`tests-data-20261107T210254Z.txt`), après une première exécution à 30/31 dont l'unique échec était un `from conftest import` tardif d'un test existant (`time_travel`), corrigé.
- Navigateur : back-office 62/62 et client 63/63 ; statique, unitaire, contrat 9/9.
- Nouveaux tests : budget de latence (45 s par transition) et « tables Delta compactes » (≤ 100 fichiers actifs par table).

## Limite connue
`OPTIMIZE` réécrit tous les fichiers de la table à chaque passage (taille cible par défaut 1 Go) : sans conséquence à cette échelle (≈ 1 Mo), à revoir (taille minimale, partitionnement par date) si les volumes grossissaient.
