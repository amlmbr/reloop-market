# Runbooks du lac de données (exploitation)

Chaque procédure donne : **préconditions**, **étapes**, **retour arrière**, **ce qui n'est pas garanti**. Statut au 2026-12-18 : procédures **écrites** ; celles qui ont été **exécutées** sont signalées. Aucune ne supprime de volume.

## 1. Un trou d'offsets Kafka est détecté (messages perdus avant lecture)
- **Symptôme** : le pipeline s'arrête (mode strict, défaut `PIPELINE_STRICT_OFFSETS=true`) et `analytics.ingest_gaps` contient une ligne (`lost_messages`, `expected_offset`, `first_available`).
- **Ce que cela veut dire** : Kafka a supprimé (rétention de 7 jours) des messages que le pipeline n'avait pas encore archivés dans `raw`. **Ces messages sont irrécupérables depuis ce lac.** Ce qui est récupérable : tout ce qui est déjà dans `raw` (copie brute) ; la reconstruction de `staging`/`curated` depuis `raw` reste possible.
- **Étapes** : (1) lire `ingest_gaps` ; (2) chercher la cause (pipeline arrêté plus de 7 jours, lag, disque) ; (3) si une source métier peut rejouer les événements (outbox des services : `outbox_events` non publiés), les republier ; (4) sinon accepter la perte **explicitement** : `PIPELINE_ACCEPT_OFFSET_LOSS=true` dans `.env`, redémarrer `spark-streaming` ; la ligne est marquée `accepted = true` ; (5) remettre la variable à `false`.
- **Retour arrière** : retirer la variable ; la ligne `ingest_gaps` reste (traçabilité).
- **Non garanti** : aucun rattrapage automatique des messages perdus.

## 2. Reset de checkpoint (rejouer le traitement)
- **Pourquoi c'est dangereux** : un checkpoint neuf repart au lot 0. Les écritures Delta sont idempotentes par `(txnAppId, txnVersion = n° de lot)` : avec le même `txnAppId`, Delta **ignorerait** les nouveaux lots 0, 1, 2… déjà vus. Le pipeline refuse donc de démarrer si le checkpoint a disparu alors que `raw` existe et que la génération n'a pas changé.
- **Préconditions** : pipeline arrêté (`docker compose stop spark-streaming`) ; sauvegarde récente (§ sauvegarde) ; décision écrite de rejouer (quelles zones).
- **Étapes** : (1) incrémenter `PIPELINE_CHECKPOINT_GENERATION` dans `.env` (`1`, puis `2`…) : les `txnAppId` deviennent `pipeline_raw_g<N>`, etc. ; (2) supprimer **uniquement** le dossier de checkpoint concerné (`mc rm --recursive --force local/<zone>/_checkpoints/<nom>`) avec le compte de maintenance ; (3) redémarrer `spark-streaming` ; (4) la déduplication par `event_id` (insertion « si absent ») évite de dupliquer `curated` ; vérifier `SELECT count(*) - count(distinct event_id) FROM curated`.
- **Retour arrière** : restaurer le checkpoint depuis la sauvegarde et remettre la génération précédente.
- **Non garanti** : un reset de la seule zone `raw` re-ingère depuis Kafka (7 jours au plus) : l'historique plus ancien n'existe plus nulle part ailleurs.

## 3. Reprise d'une demande de rapport restée « en cours »
- **Symptôme** : une demande est `RUNNING` depuis plus de 3 minutes sans `dag_run_id` utile.
- **Automatique** : le DAG `reloop_weekly_revenue_requests` (chaque minute) commence par `reconcile` : bail échu et **aucun DagRun** `request__<id>` → la demande redevient `PENDING` (même identifiant de DagRun à la reprise) ; DagRun **en cours** → rattachement ; DagRun **terminé** non clôturé → clôture avec son vrai résultat. Un DagRun déjà créé n'est jamais doublé (`DagRunAlreadyExists` = rattachement).
- **Manuel** (si Airflow est arrêté) : `UPDATE analytics.weekly_report_requests SET status='PENDING', lease_until=NULL WHERE id=<id> AND status='RUNNING'` avec le rôle propriétaire, après avoir vérifié dans Airflow qu'aucun DagRun `request__<id>` n'existe.
- **Non garanti** : un DagRun détruit manuellement dans Airflow ne se rattache plus à sa demande (état `FAILED` à poser à la main).

## 4. Publication d'un rapport hebdomadaire incomplète (PostgreSQL commité, Delta non)
- PostgreSQL et S3 ne sont **pas** une transaction : un arrêt après le commit PostgreSQL laisse les tables de consommation incomplètes. L'état de chaque cible est dans `analytics.weekly_report_publications` (`DELTA_WEEKLY`, `DELTA_DAILY` : `PENDING`/`DONE`/`FAILED`).
- **Réparer** : relancer la même semaine (back-office > Rapports > Relancer, ou le DAG). Même si les chiffres sont identiques (`UNCHANGED`), les cibles non `DONE` sont republiées ; les écritures sont des `MERGE` par clé stable (rapport/révision, jour) : aucune ligne en double.
- **Vérifier** : `SELECT target, status FROM analytics.weekly_report_publications WHERE report_id = <id>`.

## 5. E-mail de rapport à l'issue inconnue
- Le message passe `SENDING` (bail 3 minutes) **avant** l'envoi SMTP, avec un `Message-ID` stable. Un arrêt entre l'envoi et son enregistrement laisse `SENDING` puis, après le bail, un **renvoi** identifié `[doublon possible]` (en-tête `X-ReLoop-Possible-Duplicate`). SMTP seul ne garantit pas « exactement une fois » : la politique est « au moins une fois, doublon signalé ». Mailpit reste la capture de démonstration ; aucun message n'est envoyé à une boîte externe sans transport SMTP réel configuré.

## 6. Comptes S3 du lac et rotation des secrets
- Comptes : `spark_pipeline` (flux), `lake_reporting` (rapports : lit les 4 zones, écrit `consumption`), `lake_maintenance` (compaction/nettoyage : staging, curated, consumption), `lake_backup` (lecture seule du lac), `catalog_images` (images), `images_backup` (lecture seule des images). `minio-init` **échoue** si une politique ne s'attache pas.
- **Rotation** : changer la valeur `MINIO_<COMPTE>_SECRET_KEY` dans `.env` (ou supprimer la ligne puis `python scripts/setup.py`), relancer `docker compose --profile core --profile data up -d minio-init` puis les services qui utilisent le compte (`spark-batch`, `spark-snapshot`, `airflow-scheduler` pour `lake_reporting`). Retour arrière : remettre l'ancienne valeur et relancer `minio-init`.
- **Rotation de la clé de pseudonymisation** (`PSEUDO_KEY`) : voir ADR-015. Conséquence : les nouveaux codes portent un nouvel identifiant de clé (`PSEUDO_KEY_ID`) ; les anciens codes ne se recalculent plus avec la nouvelle clé ; **conserver l'ancienne clé** (coffre) tant que des données portent l'ancien identifiant, sinon la ré-identification légitime devient impossible. Les liens analytiques entre périodes de clés différentes ne sont conservés qu'après reconstruction complète depuis `raw`.

## 7. Remédiation des anciennes données (identifiant client en clair)
- **Constat** (lecture seule) : `python scripts/lake_remediation_report.py --versions 20` compte, par table et par version Delta, les lignes qui portent encore `cart:<chiffres>`.
- **Ce que le correctif ne fait pas** : les lignes **déjà écrites** gardent l'ancienne valeur ; les anciennes versions Delta (time travel) et les fichiers non encore nettoyés la contiennent aussi ; les **sauvegardes** déjà faites la contiennent.
- **Étapes (décision de l'opérateur, jamais automatique)** : (1) sauvegarde récente ; (2) `python scripts/migrate_pseudonymisation.py --yes` : reconstruit staging/curated/consumption depuis `raw` avec la nouvelle pseudonymisation (efface les zones dérivées : lire son en-tête) ; (3) `OPTIMIZE` puis `VACUUM ... RETAIN 0 HOURS` sur les tables dérivées **avec le compte `lake_maintenance`**, après avoir compris que cela supprime le time travel ; (4) traiter les anciennes sauvegardes : les conserver sous accès restreint jusqu'à leur expiration, ou les remplacer par une nouvelle sauvegarde puis détruire les anciennes selon la politique de rétention ; (5) relancer le rapport de remédiation.
- **`raw` n'est pas modifiée** (copie brute, accès restreint) : elle contient toujours les identifiants d'origine. C'est une limite assumée.

## 8. Maintenance Delta (compaction, nettoyage)
- La compaction automatique (fichiers trop nombreux) existe dans le pipeline. Un `VACUUM` supprime physiquement des fichiers et **le time travel avant la date de rétention** : ne jamais le lancer sans sauvegarde ni sans vérifier qu'aucun lecteur (rapport en cours, restauration de test) n'utilise une version plus ancienne. Compte à utiliser : `lake_maintenance`.
