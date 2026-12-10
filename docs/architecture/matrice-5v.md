# Matrice des 5V de ReLoop — mesurée

> Cadre d'**analyse et de dimensionnement**, pas cinq outils installés ni cinq garanties acquises. Chaque chiffre vient de `scripts/measure_5v.py` ; le détail brut est dans [`docs/evidence/5v-mesures-20261210.json`](../evidence/5v-mesures-20261210.json). Les mesures ont été prises sur un **poste de développement** (Windows 11, Docker Desktop, 15 Go de mémoire), jeu de données de démonstration et de recette. Rien n'est extrapolé : **un petit jeu n'est pas présenté comme plusieurs millions d'événements traités**.
>
> Rejeu : `python scripts/measure_5v.py all --runs 15 --burst 10000 --json docs/evidence/5v-mesures-AAAAMMJJ.json` (ou une partie : `volume`, `velocity`, `variety`, `veracity`, `value`). La mesure de vélocité doit tourner **seule** sur le poste (aucune suite lourde en parallèle) : une première mesure faite pendant un build Maven a été écartée pour cette raison.

## Volume
| Mesure | Valeur (2026-12-10) |
|---|---|
| Événements écrits dans Kafka depuis l'origine (4 topics, 3 partitions chacun) | 60 463 (commandes 6 206 · stock 42 969 · paiements 5 478 · réparations 5 810) |
| Événements encore conservés dans Kafka (rétention 7 jours par défaut du broker) | 30 211 |
| Zone `raw` (Delta) | 60 463 lignes, 7,5 Mo, 19 fichiers |
| Zone `curated` (dédoublonnée) | 58 598 lignes, 6,9 Mo |
| Quarantaine | 687 lignes, 0,1 Mo |
| Base PostgreSQL (toutes les bases de service) | 47,2 Mo ; 94 tables, six schémas |
| Activité réelle récente | 450 à 667 commandes par jour sur les quatre derniers jours (développement et recette, pas de la production) |
| **Protocole de charge synthétique** | 10 000 réceptions de stock saines sur 10 000 références neuves, envoyées en une rafale (voir Vélocité) ; **ajoutées au lac comme événements synthétiques** (elles gonflent `raw` et `curated` de 10 000 lignes ; les rapports les excluent) |

Lecture honnête : on parle de **dizaines de milliers d'événements**, pas de millions. Le dimensionnement (partitions, rétention, mémoire) n'a pas été éprouvé à plus grande échelle.

## Vélocité
Objectifs choisis, avec leur justification, puis valeurs **mesurées** (15 exécutions complètes du cycle « stock bas » ; avec 15 valeurs, **p99 est le maximum observé**) :

| Étape | Objectif (justification) | p50 | p95 | p99 (= max) |
|---|---|---|---|---|
| Événement → alerte vue par **Flink** (shadow) | ≤ 5 s (règle à état par clé, sans fenêtre) | 0,13 s | 0,25 s | 0,26 s |
| Événement → alerte écrite par **Spark** (propriétaire) | ≤ 30 s au p95 (budget d'une opération logistique, qui n'agit pas à la seconde ; le budget des tests est de 45 s) | 22,7 s | 24,3 s | 26,2 s |
| Événement → incident visible par l'**API** | ≤ 30 s au p95 | 23,2 s | 24,8 s | 26,6 s |
| Alerte écrite → incident visible par l'API | ≤ 2 s | 0,47 s | 0,66 s | 0,72 s |
| Incident → e-mail dans le serveur de capture | ≤ 10 s (tour du worker toutes les 5 s) | 1,7 s | 4,9 s | 5,0 s |
| Événement → e-mail | ≤ 60 s | 24,0 s | 29,1 s | 29,6 s |

| Autre mesure | Valeur |
|---|---|
| Débit sous la rafale synthétique (10 000 événements, de la publication au traitement complet) | **Flink 6 435 événements/s** (1,55 s) ; **Spark 351 événements/s** (28,5 s) ; producteur 97 721 événements/s. Objectif : au moins 100 événements/s soutenus (le flux réel observé est de l'ordre d'un événement toutes les dix secondes) |
| Retard (lag) au repos | 0 message pour Flink (offsets validés) et 0 pour l'ingestion de Spark |
| Reprise après perte du TaskManager de Flink | **11,6 s** jusqu'au retour à l'état RUNNING ; résultat identique après reprise (test) |
| Reprise de Spark après arrêt brutal | prouvée par `test_hard_kill_of_spark_loses_nothing_and_duplicates_nothing` (mesure chiffrée non refaite ici) |

À retenir : le cycle complet est aujourd'hui dominé par **Spark** (micro-lots de 5 s et compaction). Flink détecte la même condition en une fraction de seconde, mais il est en **mode shadow** : tant qu'il n'est pas propriétaire de la règle, la vitesse affichée à l'utilisateur est celle de Spark. La rafale mesure un cas favorable (références neuves, aucune alerte) sur une seule machine ; elle ne dit rien d'un débit en production.

## Variété
Sources et formats **effectivement intégrés** : SQL (six schémas PostgreSQL, 94 tables) ; documents MongoDB (catalogue à schéma souple) ; événements Kafka JSON à enveloppe versionnée ; fichiers de réception CSV, XLSX et JSON (extraction, validation, exécution par l'assistant) ; lac Delta/Parquet sur MinIO ; exports PDF, CSV, XLSX.
**Non intégrés, donc non annoncés** : OCR ou ingestion de documents scannés (A7 non développé) ; flux de livraison sur Kafka ; catégorie de produit dans les événements.

## Véracité
| Contrôle | Mesure |
|---|---|
| Validation de schéma avec quarantaine motivée | 687 événements rejetés sur 60 463 (1,1 %) ; motifs : total de commande invalide 91, type inconnu 91, JSON/schéma/identifiant/date invalides 76 chacun, date dans le futur 49 |
| Déduplication | 1 178 doublons écartés entre `staging` et `curated` ; identifiants uniques dans `curated` (vérifié) |
| Événements tardifs | 2 224 conservés et signalés (jamais perdus ; ils ne modifient plus une fenêtre close) |
| Contraintes en base | 230 contraintes `CHECK`, 51 clés étrangères, 119 clés primaires ou uniques |
| Données de recette séparées | 24 398 événements synthétiques identifiés (40 % de `curated`) ; exclus des rapports |
| Rapprochement batch / streaming | `test_batch_reconciliation_explains_every_streaming_difference`, `test_stock_rebuilt_from_event_deltas_equals_the_inventory_tables` |
| Rapprochement moteur rapide / vérité | Flink = recalcul indépendant sur 4 994 clés ; rapport hebdomadaire = recalcul indépendant sur deux semaines |
| Protection des identifiants | pseudonymisation dès `staging` (ADR-015) ; la zone `raw` reste brute, à accès restreint (limite assumée) |
| Défauts réels trouvés par ces contrôles | `event_id` réutilisés par le générateur de test (déduplication globale de Spark contre déduplication par clé de Flink) ; numéros de commande réutilisés après remise à zéro de la base (475 sur 1 119) |

## Valeur
| Catégorie | Contenu |
|---|---|
| **Observé** | 4 931 incidents d'alerte ouverts, 20 résolus, 63 e-mails d'alerte envoyés au serveur de capture (file d'envoi) ; 4 révisions de rapport hebdomadaire pour 3 semaines (dont 1 correction) ; **aucun incident n'a été acquitté par une personne dans ces données** : aucun délai de traitement réel n'a donc pu être mesuré |
| **Hypothèse (non mesurée)** | le rapport hebdomadaire remplacerait une consolidation manuelle de tableur ; l'alerte avant rupture réduirait les commandes bloquées |
| **Objectif** | alerte visible de l'API en moins de 30 s au p95 ; aucun e-mail en double par révision de rapport |

Aucun pourcentage de gain n'est avancé : il n'existe aucune donnée d'exploitation réelle. Les observations ci-dessus prouvent que les fonctions marchent, pas qu'elles font gagner du temps.
