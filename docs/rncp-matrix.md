# Matrice RNCP40875 — Bloc 1 (compétences C1.1 à C2.4)

> Version de code examinée : dépôt du **2026-11-20**, après la refonte des paquets (ADR-012). Statuts : **vérifié** (une commande a été exécutée sur de vrais moteurs et son résultat est conservé), **partiel** (une partie de l'attendu seulement), **absent**, **non exécuté** (code ou configuration écrits, jamais exercés). Les chiffres viennent de `docs/evidence/refonte-structure-20261120/RAPPORT.md`. **Mise à jour du 2026-12-08** pour C1.3 (pseudonymisation), C1.4 et C2.1 ; les autres lignes gardent leur date.
> Source des critères : *Fiche épreuve Bloc 1 – EC1* et *Grilles d'évaluation Bloc 1* (niveaux 0, 2, 3 et 5, certificateur Efrei). L'auto-évaluation ci-dessous n'attribue **aucune note** : elle indique quelle preuve existe pour chaque critère.

## Synthèse

| Compétence | Ce que le jury évalue | Statut | Preuve principale |
|---|---|---|---|
| C1.1 | Base relationnelle : structure, intégrité, performance | **Vérifié** | `tests/integration/db` (137), `EXPLAIN` avant/après, sauvegarde + restauration testées |
| C1.2 | Base NoSQL selon les données et usages | **Vérifié** | `test_mongo_catalog.py` (13), `test_catalog_graphql.py` (29), ADR-002 |
| C1.3 | Lac de données : zones, batch et streaming, protection, catalogue | **Vérifié (réserves)** | 4 zones, quarantaine, **pseudonymisation dès staging (ADR-015, 24 nov.)** ; batch limité à la réconciliation ; raw non pseudonymisée, pas de chiffrement au repos |
| C1.4 | Scalabilité, disponibilité, résilience | **Partiel** | (2026-12-10 : reprise du TaskManager Flink mesurée à 11,6 s, résultat identique ; arrêt de l'envoi SMTP puis reprise. 2026-12-11 : **JobManager tué puis redémarré**, reprise depuis le point de contrôle sans incident ni e-mail en double ; **worker de notifications arrêté**, notification conservée en file puis envoyée une fois, alerte technique reçue ; JobManager unique, redémarrage manuel, pas de haute disponibilité) résilience vérifiée (timeout, retry, circuit, bulkhead, panne volontaire) ; deux instances par service et cluster Kubernetes local à trois nœuds (ADR-024) ; **pas de haute disponibilité** : une seule machine, bases, Keycloak et Kafka en un exemplaire ; [disponibilite-et-pannes.md](architecture/disponibilite-et-pannes.md) |
| C2.1 | API : utilité, exposition, interopérabilité, authentification/autorisation | **Vérifié** | contrats OpenAPI/GraphQL, **gateway NGINX Open Source + validateur JWT** (migration du 2026-11-20), 401/403/429/succès exercés ; surcoût mesuré +3,7 ms |
| C2.2 | Système distribué en streaming | **Vérifié** (état du 2026-11-20) | Kafka 3 partitions, Spark, fenêtres, watermark, checkpoints, arrêt brutal de Spark |
| C2.3 | Transformation et intégration fiables | **Vérifié** (état du 2026-11-20) | raw → staging → curated → consumption, rejets motivés, déduplication |
| C2.4 | Optimisation et indicateurs | **Partiel** | compaction Delta mesurée avant/après ; **protocole reproductible `scripts/measure_5v.py` (2026-12-10)** : latences événement → alerte, API et e-mail sur 15 exécutions (p50/p95/max), débit sous rafale synthétique de 10 000 événements, retard, reprise ; comparaison Spark (22,7 s) et Flink (0,13 s) ; [matrice des 5V](architecture/matrice-5v.md). Charge de production non éprouvée, un seul poste |

## Détail : exigence → implémentation → test → résultat → preuve

### C1.1 — Base de données relationnelle
| Exigence | Implémentation | Test | Résultat | Preuve | Statut |
|---|---|---|---|---|---|
| Modèle et migrations | PostgreSQL 16.6, un schéma + un rôle par service ; migrations Flyway `V*.sql` jamais modifiées après application | `tests/integration/db/test_postgres_structure.py` (36) | passe | `docs/architecture/data-model.md`, `data-dictionary.md` | Vérifié |
| Intégrité | clés étrangères internes, `CHECK` sur quantités et montants, déclencheur de capacité d'entrepôt, transaction de commande | `test_postgres_data.py` (20), `test_units_repairs_schema.py` (11) | passe | `docs/evidence/db-from-scratch-20261103T102421Z.txt` | Vérifié |
| Performance | index, `stock_movements` partitionné, `EXPLAIN` avant/après | `scripts/explain_demo.py` | plan avant/après conservé | `docs/evidence/explain-demo-20261103T102038Z.md` | Vérifié |
| Sauvegarde et restauration | `pg_dump` + restauration isolée vérifiée | `scripts/backup_restore_check.py` | restauration identique | `docs/evidence/backup-restore-20261103T101922Z.md` | Vérifié (exécution du 2026-11-03) |
| Justification du choix | ADR-001, ADR-004 | — | — | `docs/adr/` | Vérifié |

### C1.2 — Base non relationnelle
| Exigence | Implémentation | Test | Résultat | Preuve | Statut |
|---|---|---|---|---|---|
| Choix NoSQL justifié par les données | MongoDB 7.0.16 : attributs différents selon la catégorie de pièce (pompe, carte, moteur, capteur, accessoire) | — | — | ADR-002, `init-catalog.js:40-53` | Vérifié |
| Validation et unicité | validateur JSON Schema (`additionalProperties:false`), index uniques `product_id`, `sku` | `test_mongo_catalog.py` (13) | passe | `init-catalog.js:129-130` | Vérifié |
| Index d'usage (catégorie, recherche nom/description) | index composé et index texte | `test_expected_indexes_exist`, `test_text_search_uses_text_index` | passe | `init-catalog.js:132-138` | Vérifié |
| CRUD par l'API GraphQL | Strawberry GraphQL + FastAPI | `tests/integration/auth/test_catalog_graphql.py` (29) | passe | [inventaire-technologies.md](architecture/inventaire-technologies.md) | Vérifié |
| Usages analytiques ou IA | catalogue lu par recommandations (A4), rapprochement (A3), assistant (A6) | `tests/integration/repairs` (52) | passe | fiches `docs/innovations/` | Vérifié |

### C1.3 — Lac de données (Data Lake)
| Exigence | Implémentation | Test | Résultat | Preuve | Statut |
|---|---|---|---|---|---|
| Quatre zones sur stockage objet | MinIO ; `raw`, `staging` (`events_valid`, `quarantine`), `curated`, `consumption` ; Delta Lake 4.0.1 | `test_pipeline.py::test_the_four_zones_hold_delta_tables`, `test_zone_counts_are_consistent…` | passe (31/31, 2026-11-20) | `Backend/data/streaming/pipeline.py:49-57` | Vérifié |
| Batch **et** streaming | streaming Spark en continu ; batch `spark-batch` (profil `batch`) = **réconciliation** du streaming, pas une chaîne d'ingestion indépendante | `test_batch_reconciliation_explains_every_streaming_difference` | passe (31/31, 2026-11-20) | `Backend/data/streaming/batch.py` | Partiel |
| Qualité et quarantaine avec motifs | événements invalides écartés vers `staging/quarantine` avec leurs motifs | `test_raw_zone_keeps_everything_untouched…` | passe (31/31, 2026-11-20) | `pipeline.py` | Vérifié |
| Pseudonymisation des emails dès staging | code HMAC à clé dès staging, clé hors dépôt (ADR-015) ; l'e-mail est de plus interdit par le contrat d'événement | `test_pseudonymisation.py` | passe (39/39, 2026-12-08) | ADR-015 | Vérifié (raw conservée brute) |
| Accès limité à `raw` | identifiants MinIO du pipeline (clé dédiée) ; politique `pipeline-policy.json` | — | non testé par un test d'accès refusé | `Backend/data/minio/pipeline-policy.json` | Non exécuté |
| Catalogue de données et traçabilité | `gen_catalog.py` (origine, responsable, mise à jour par jeu de données) ; `event_id`, `batch_id` | génération du catalogue | à jour | `docs/architecture/data-catalog.md` | Vérifié |
| Time-travel | lecture d'une version antérieure de `curated` | `test_time_travel_reads_an_earlier_version_of_curated` | passe (31/31, 2026-11-20) | `tests/integration/data/test_pipeline.py:209` | Vérifié |

### C1.4 — Infrastructure scalable et résiliente
| Exigence | Implémentation | Test | Résultat | Preuve | Statut |
|---|---|---|---|---|---|
| Frontières de services | un service = un schéma ; aucune FK ni jointure entre services ; `product_id`/`order_id` vérifiés par API | `tests/integration/db` (droits par rôle) | passe | [structure-des-dossiers.md](architecture/structure-des-dossiers.md) | Vérifié |
| Timeout, retry, circuit breaker, bulkhead | Resilience4j (`ResilientHttpClient`) | `test_inventory_outage_opens_the_circuit_then_saga_resumes…`, `test_payment_timeout_is_reconciled_without_double_payment` | 234 tests de services passent | `docs/architecture/saga-and-resilience.md` | Vérifié |
| Panne volontaire | arrêt d'un service ; gateway : 504 en ≈ 2 s (arrêté) ou ≈ 11 s (gelé) ; reprise de la Saga | `test_stopped_or_frozen_upstream_gives_a_clean_problem…` | passe | `docs/architecture/gateway.md` | Vérifié |
| Haute disponibilité | deux copies de chaque service applicatif dans un cluster local, nœud de travail vidé sans erreur sur des lectures ; une seule machine, bases, Keycloak et Kafka en un exemplaire | `tests/k8s` (15) | passe (2026-12-08) | `docs/evidence/kubernetes-20261208-pipeline.txt` | **Partiel** (démonstration, pas de haute disponibilité réelle) |
| Passage à l'échelle | partitions Kafka (3) ; deux instances par service derrière un répartiteur ; **débit non mesuré** | `tests/replicas`, tests d'envois simultanés | passe (2026-12-08) | `docs/evidence/deux-instances-20261208.txt` | Partiel : fonctionnement à deux vérifié, montée en charge non mesurée |
| Reprise d'un moteur de flux | perte du TaskManager de Flink : reprise au dernier point de contrôle | `test_the_job_survives_the_loss_of_its_task_manager_without_changing_the_result` ; `scripts/measure_5v.py velocity` | retour à RUNNING en 11,6 s, résultat identique | `docs/evidence/5v-mesures-20261210.json` | Vérifié (un TaskManager, un poste) |
| Reprise de l'envoi d'e-mails | serveur SMTP arrêté puis relancé : notifications en attente, reprises bornées, aucun doublon | `test_an_smtp_outage_neither_blocks_the_engine_nor_loses_the_notification` | passe | ADR-033 | Vérifié (capture seulement) |
| Disponibilité du job Flink | JobManager unique, points de contrôle en volume local | — | perte du JobManager = rejeu depuis l'instantané (non mesuré) | ADR-034 | **Absent** (pas de haute disponibilité) |

### C2.1 — API
| Exigence | Implémentation | Test | Résultat | Preuve | Statut |
|---|---|---|---|---|---|
| Contrats d'abord | OpenAPI `reloop-api.v1.yaml`, GraphQL `catalog.graphql`, événements `envelope.v1.json`, **Protobuf** `inventory.proto` (gRPC interne, TLS mutuel) | `tests/contract` (55), `test_grpc_inventory.py`, `test_grpc_revocation.py` | passe (2026-12-08) | `Backend/contracts/`, ADR-021 | Vérifié |
| Produit Gateway | **NGINX Open Source 1.28.3** + `gateway-auth-service` (Spring Cloud Gateway 5.0.2 conservé : retour arrière) | `test_gateway.py` (18), `test_nginx_gateway.py` (21), `test_recette_via_nginx.py` (5), `test_gateway_config.py` (6) | passent | [rapport de migration](evidence/migration-nginx-20261120/RAPPORT.md), [inventaire-technologies.md](architecture/inventaire-technologies.md) | Vérifié |
| Authentification (401) | JWT Keycloak validé par JWKS (RS256, `iss`, `aud`, expiration) à la gateway **et** dans chaque service | `test_401_for_absent_garbage_tampered_and_id_tokens`, `test_keycloak_oidc.py` (21) | passe | `SecurityConfig.java:58-73` | Vérifié |
| Autorisation (403) et succès | rôles `admin`, `catalog_manager`, `analyst`, `logistics`, `service_account` (+ `sales`, `customer`) ; droits par route et par opération GraphQL | `test_401_and_403`, `test_roles_without_write_right_cannot_mutate`, `test_services_still_enforce_rights_behind_the_gateway` | passe | [authentication.md](architecture/authentication.md) | Vérifié |
| Contrôle d'objet (client ↔ dossier ou commande) | 404 pour la commande ou le dossier d'un autre | `test_customer_cannot_read_or_list_another_customers_orders`, `tests/integration/repairs` | passe | `OrderService.detail`, `RepairService._load` | Vérifié |
| Journal des refus sans jeton | logger `reloop.audit` : identité, rôles, méthode et chemin ; jamais le jeton | `ProblemAuthHandlersTest` (JUnit), `test_401_is_logged_without_token_content` | passe (18 JUnit, 76 tests d'authentification) | `ProblemAuthHandlers.java`, `GlobalExceptionHandler.java` | Vérifié |

### C2.2 — Streaming distribué
| Exigence | Implémentation | Test | Résultat | Preuve | Statut |
|---|---|---|---|---|---|
| Kafka, partitions, consommateurs | 3 partitions par topic ; relais d'outbox → Kafka ; Spark lit Kafka | `test_topics_exist_with_three_partitions` | passe (31/31, 2026-11-20) | `docker-compose.yml:483` | Vérifié |
| Fenêtres, état, watermark | fenêtres d'une minute, watermark de 10 min, état par clé (stock) | `test_order_peak_raises_a_spike_alert…`, `test_stock_rebuilt_from_event_deltas…` | passe (31/31, 2026-11-20) | `pipeline.py:396-420` | Vérifié |
| Reprise après arrêt brutal | checkpoints S3 ; `txnAppId`/`txnVersion` | `test_hard_kill_of_spark_loses_nothing_and_duplicates_nothing`, `test_kafka_outage_does_not_lose_events…` | passe (31/31, 2026-11-20) | `pipeline.py:293,401-420` | Vérifié |
| Garantie obtenue | **au moins une fois** à la lecture, **effet exactement une fois** à l'arrivée en `curated` (déduplication par `event_id` + écritures transactionnelles Delta) | `test_outbox_is_drained_and_every_event_reaches_curated_exactly_once`, `test_chaos_run_matches_the_expected_counts_exactly` | passe (31/31, 2026-11-20) | ADR-007 | Vérifié (sorties `consumption` : recalcul par clé, pas exactement-une-fois formel) |

### C2.3 — Transformation fiable
| Exigence | Implémentation | Test | Résultat | Preuve | Statut |
|---|---|---|---|---|---|
| Règles raw → staging → curated → consumption | validation du contrat d'événement, quarantaine, déduplication, agrégats | `test_raw_zone_keeps_everything_untouched_and_curated_is_a_subset_of_staging`, `test_duplicates_are_counted_by_the_pipeline_status` | passe (31/31, 2026-11-20) | `pipeline.py:1-15` | Vérifié |
| Chaîne réelle de bout en bout | commande réelle → outbox → Kafka → Spark → analytics → API | `test_real_order_flows_through_the_whole_chain_once` | passe (31/31, 2026-11-20) | `docs/evidence/tests-data-20261107T210254Z.txt` | Vérifié |
| Cohérence analytique | stock reconstitué depuis les deltas = tables d'inventaire | `test_stock_rebuilt_from_event_deltas_equals_the_inventory_tables` | passe (31/31, 2026-11-20) | idem | Vérifié |

### C2.4 — Optimisation
| Exigence | Implémentation | Test | Résultat | Preuve | Statut |
|---|---|---|---|---|---|
| Levier mesuré avant/après | compaction `OPTIMIZE` des tables Delta : alerte de stock bas 60,3 s → 21,1 s ; résolution 42,3 s → 18,6 s | `test_delta_tables_are_kept_compact`, `test_low_stock_alert_cycle_meets_its_latency_budget` ; sonde `scripts/probe_stock_alert.py` | passe le 2026-11-20 (budget de latence respecté) ; mesure chiffrée du 2026-11-07, non rejouée | `docs/evidence/stock-alert-latency.md`, `stock-alert-probe-before.json`, `…-after.json` | Vérifié |
| Indicateurs : latence, lag, débit, taille des fichiers, durée des lots | `reloop_pipeline_age_seconds`, `reloop_pipeline_ingested_offset` + `kafka-exporter` (lag), journal Spark (durée des lots), nombre de fichiers Delta | `test_pipeline_lag_is_a_real_number_near_zero_when_the_pipeline_is_healthy` | passe (31/31, 2026-11-20) | `Backend/observability/` | Partiel : latence **événement → écran** mesurée sur **un** scénario ; pas de p95 sur un volume ; débit non mesuré en charge |
| Protocole reproductible volumes, partitions, débit, latences, reprise | `scripts/measure_5v.py all` (`--runs`, `--burst`) | exécuté le 2026-12-10, seul sur le poste | 15 cycles : événement → API p50 23,2 s, p95 24,8 s ; événement → e-mail p50 24,0 s ; rafale de 10 000 événements : Flink 6 435 événements/s, Spark 351 événements/s ; retard nul | `docs/architecture/matrice-5v.md`, `docs/evidence/5v-mesures-20261210.json` | Vérifié (poste unique, jeu de démonstration) |
| Comparaison avant/après un changement de moteur | Flink en shadow face à Spark, même règle, mêmes événements | `test_flink_alerts.py` (7), recalcul indépendant | Flink 0,13 s contre Spark 22,7 s au p50 ; 4 993 des 4 994 clés d'accord (écart expliqué) | ADR-034 | Vérifié |
| Levier chiffré sur le calcul batch | calcul Spark du rapport hebdomadaire par Airflow | `test_weekly_report.py` | environ 60 à 70 s pour deux semaines ; 2 à 3 minutes pour une demande complète | ADR-035 | Vérifié (une machine) |

## Points à faire préciser par le certificateur
1. **Calcul du total « sur 20 »** : huit compétences notées 0, 2, 3 ou 5 donnent au plus 40 points ; la grille ne dit pas comment ramener ce total à 20 (division par 2 ? pondération par compétence ?).
2. **Pondération** dossier écrit (40 %) et passage devant le jury (60 %) : la grille fournie ne note que la soutenance ; la note du dossier n'a pas de grille dans les documents lus.
3. **Individualisation de la note** dans une évaluation collective : critères et fiche individuelle non précisés.
4. **Durée** : 30 minutes dont 5 de délibération (fiche officielle) contre 20 à 30 minutes de soutenance (sujet Word) ; aucune convocation postérieure n'a été fournie.
5. **Pseudonymisation** : mise en œuvre le 2026-11-24 (code à clé dès staging). Reste à confirmer par l'enseignant que conserver la zone raw brute (accès restreint) est acceptable, et si une anonymisation des agrégats est attendue en plus.
6. **Batch** : la réconciliation batch du streaming suffit-elle à « batch et streaming », ou une ingestion batch indépendante est-elle attendue ?

> **Mise à jour 2026-11-23 (refonte visuelle)** : C1.2 (modèle `images[]` : provenance, licence, niveau de représentation, tests catalogue) ; C2.x (interfaces : accessibilité automatisée axe, contrastes mesurés, e2e navigateur). Statuts et limites : [rapport de clôture](evidence/cloture-20261120/RAPPORT.md) §4 — la refonte n'a fait passer aucune ligne de « prévu » à « vérifié » sans preuve exécutée.
