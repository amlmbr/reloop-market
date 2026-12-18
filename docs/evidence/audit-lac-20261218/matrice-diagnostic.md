# Matrice de diagnostic de l'audit (lac, reporting) — état au 2026-12-18

Source vérifiée : branche `experience-marketplace-20261217`, SHA `81dd17f` (dernier commit local, rien poussé). L'audit a lu GitHub au SHA `13911293d755`. Chaque ligne a été relue **dans le code actuel** : aucune déduction d'une simple configuration d'exemple. Statuts : **présent** (le défaut existe encore), **corrigé**, **non applicable**, **non vérifié**. Colonne « Preuve » : ce qui a été lu ; les tests qui reproduisent le défaut avant correction viennent ensuite et sont listés dans le rapport final.

## A. Les deux familles de rapports

| # | Constat de l'audit | Statut | Fichier / fonction | Preuve (lecture du code) |
|---|---|---|---|---|
| R1 | DAG financier le lundi 08:00 Europe/Paris, semaine civile précédente complète | **confirmé** | `Backend/data/airflow/dags/weekly_revenue_report.py` (`schedule="0 8 * * 1"`, `resolve_period`) ; `reloop_reporting/periods.py` (`last_completed_week`) | le contrôle `controls` accepte 167, 168 ou 169 heures (changement d'heure). **Test de changement d'heure : à écrire/relire** (non vérifié) |
| R2 | `spark-submit weekly_revenue_job.py` sur une version Delta curated figée ; publication PostgreSQL analytics + tables de consommation Delta ; Kafka = transport | **confirmé** | `weekly_revenue_job.py` `main` : `versionAsOf` sur `DESCRIBE HISTORY … LIMIT 1` ; `store.publish_report` puis `publish_delta` | la version est figée **après** une lecture séparée de la dernière version (deux lectures, une seule version utilisée ensuite) |
| R3 | Circuit assistant `daily` / `weekly` / `on_demand`, Python déterministe, droits de l'appelant ; ordonnanceur interne 06:00 Paris avec identité de service | **confirmé, configuration effective à lire à l'exécution** | `Backend/services/assistant-service/app/core/config.py` (`automation_report_hour = 6`), `services/reporting.py` | valeur par défaut 6 lue ; valeur effective dans l'image en marche : **non vérifié** (sans afficher de secret) |
| R4 | Le rapport assistant additionne `PAID`, `PREPARING`, `SHIPPED`, `DELIVERED` : pas le financier | **confirmé** | `assistant-service/app/services/reporting.py` ligne 16 (`PAID_STATUSES`) | somme de `total_cents` des commandes ; le DAG calcule paiements confirmés moins remboursements |

Fiches de définition par indicateur et rapprochement sur un jeu fictif : **à faire** (livrable de clôture).

## B. Chantier 1 — confidentialité et droits

| # | Constat | Statut | Fichier / fonction | Preuve |
|---|---|---|---|---|
| C1.1 | `aggregate_id=cart:<customerId>` écrit par le producteur, conservé en clair par le pipeline | **présent** | producteur : `CartServiceImpl` (`outbox.write("cart.updated", "cart", "cart:" + customerId, …)`) ; `Backend/data/event-generator/generate.py` ligne 86 ; pipeline : `streaming/pipeline.py` `typed()` (`F.col("e_agg").alias("aggregate_id")`) | `pseudonym.redact_payload` ne traite que le contenu ; `_redact_envelope` ne masque que ce qui ressemble à une adresse e-mail |
| C1.2 | Enveloppe, colonne `aggregate_id`, quarantaine, clés Kafka, `correlation_id` | **présent** (`aggregate_id` en staging, curated et quarantaine) ; clés Kafka et `correlation_id` : **non vérifié** | `pipeline.py` `typed`, `process_batch` (`PSEUDO_TEXT(F.col("value"))` pour la quarantaine) | la quarantaine pseudonymise le contenu mais garde l'enveloppe lisible |
| C1.3 | Messages illisibles : politique de conservation ; une expression régulière ne couvre pas toute donnée personnelle | **présent** | `pseudonym.redact_text` (repli par expressions régulières) | le repli ne reconnaît que `customer_id` et les adresses e-mail |
| C1.4 | Identités S3 séparées ; échec de `minio-init` visible | **présent** | `Backend/data/minio/init.sh` lignes 12 et 16 : `… attach … || true` ; une seule politique `reloop-pipeline` pour ingestion, transformation, lecture et maintenance | `product-images` est déjà isolé (compte `catalog_images`, politique dédiée) : **à conserver** |
| C1.5 | Remédiation des anciennes données, rotation des clés | **absent** | — | aucun runbook trouvé (`docs/`, `Backend/data/README.md`) ; l'identifiant de clé `PSEUDO_KEY_ID` existe (ADR-015) |

## C. Chantier 2 — cohérence et reprise

| # | Constat | Statut | Fichier / fonction | Preuve |
|---|---|---|---|---|
| C2.1 | Front de progression curated par partition ; `versionAsOf` ; manifeste | **présent** | `streaming/snapshot.py` `main` | la garde ne contrôle que **raw** (`raw_max`) ; `curated` est lu à sa dernière version sans `versionAsOf` ; une partition sans message est absente de `kafka_earliest` sans erreur |
| C2.2 | Publication : PostgreSQL commité avant deux écritures Delta ; une relance `UNCHANGED` saute leur réparation | **présent** | `weekly_revenue_job.py` `main` : `if result.outcome != "UNCHANGED": publish_delta(...)` | une panne après le commit PostgreSQL laisse Delta incomplet, et la relance ne le répare pas |
| C2.3 | Perte d'offsets Kafka explicite | **présent** | `pipeline.py` ligne ~497 : `failOnDataLoss=false` | un trou après rétention est sauté en silence |
| C2.4 | Reset de checkpoint et `txnAppId` | **présent** | `pipeline.py` : `txnAppId` fixes (`pipeline_raw`, `pipeline_process_valid`, `_quarantine`, `_curated`) avec `txnVersion = batch_id` | un checkpoint neuf repart au lot 0 avec le même identifiant d'application : Delta peut ignorer les nouvelles écritures |
| C2.5 | Propriétaire unique des effets d'une règle d'alerte ; comparaison shadow | **à préserver** | `Backend/data/flink-alerts/`, `insights-service` | **non vérifié** dans ce passage ; aucune modification prévue sans test |

## D. Chantier 3 — sauvegarde et durabilité

| # | Constat | Statut | Preuve |
|---|---|---|---|
| C3.1 | Sauvegarde limitée à PostgreSQL et MongoDB | **présent** | `scripts/backup_restore_check.py` : `pg_dump` + `mongodump` seulement ; ni MinIO, ni Parquet, ni `_delta_log`, ni checkpoints, ni images |
| C3.2 à C3.5 | Capture cohérente, restauration isolée mesurée (RPO/RTO), rétention, démo mono-hôte vs production | **absent** | aucun script ni runbook |

## E. Chantier 4 — Airflow, qualité, performance

| # | Constat | Statut | Fichier / fonction | Preuve |
|---|---|---|---|---|
| C4.2 | Demande de rapport abandonnée `RUNNING` entre sa prise et `trigger_dag` | **partiellement présent** | `weekly_revenue_requests.py` `forward` ; `store.next_pending_request` | le `run_id` est déjà déterministe (`request__<id>`), mais la demande passe `RUNNING` sans bail ni rattrapage si le processus s'arrête avant ou après `trigger_dag` |
| C4.3 | Exception de lecture de quarantaine transformée en zéro rejet ; complétude par source | **présent** | `weekly_revenue_job.py` `aggregate` : `except Exception: quarantined = 0` ; `fresh = max(ingested_at)` | table absente, panne et corruption sont confondues ; `max(ingested_at)` global ne prouve pas la complétude |
| C4.4 | Issue inconnue entre envoi SMTP et enregistrement `SENT` | **présent** | `reloop_reporting/notify.py` `notify` | `send_message` puis `record_notification(... "SENT")` : un arrêt entre les deux envoie un second e-mail à la reprise |
| C4.5 | Validation par type et version, schémas exécutables ; contradiction à même `event_id` | **présent (partiel)** | `pipeline.py` `EVENT_TYPES`, `PAYLOAD_RULES` (expressions régulières), `process_batch` : `valid.dropDuplicates(["event_id"])` | deux événements de même `event_id` mais de contenu différent : l'un est gardé arbitrairement, la contradiction n'est pas détectée |
| C4.6 | Mesures (débit, latences p50/p95/p99, fraîcheur par étape…) | **non vérifié** | — | aucune mesure de référence trouvée dans `docs/evidence` pour le lac (à mesurer) |
| C4.7 | `close_request` en `all_done` peut masquer un échec en amont | **présent** | `weekly_revenue_report.py` : `notified >> close_request()` avec `trigger_rule="all_done"`, seule feuille | l'état du DagRun suit les feuilles : si `close_request` réussit, la passe est « réussie » même si `compute` a échoué. **Reproduction à écrire** |
| C4.8 | Cartographie de l'orchestration | **à écrire** | DAG : `weekly_revenue_report` (lundi 08:00), `weekly_revenue_requests` (chaque minute), `pipeline_monitor` (5 min), `event_contract_check` (15 min) | Spark streaming et Flink sont des services Compose continus, non pilotés par Airflow |

## F. Hors audit : constats de la session

- Pile locale : `docker-compose.replicas.yml` existe déjà (deux instances de chaque service derrière un répartiteur, tests `tests/replicas`). Voir `docs/scalabilite.md` pour l'extension à N instances.
- Anomalies ouvertes conservées : 503 réparations → stock ; premier appel orders → paiement (échec intermittent, cause non établie) ; conteneur de migration `analytics` périmé après reconstruction ; 8 références sans photo ; 9 photos approximatives.
