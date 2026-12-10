# Matrice finale — livraison, réparations, alertes, architecture Lambda, Flink et reporting hebdomadaire

Date : 2026-12-10. Branche `structure-backend-frontend-android`. **Code testé : commit `660ebc5`**, plus les correctifs du commit `6267af5` (mise en page du PDF, attente d'un test navigateur, script de mesure) ; les tests concernés par ces correctifs ont été rejoués (voir « Écarts »). Poste de développement unique (Windows 11, Docker Desktop, 15 Go). Aucun envoi d'e-mail réel, aucun paiement réel, aucune publication : tout e-mail de recette est allé dans le serveur SMTP de **capture** (Mailpit).

Statuts : **conforme et vérifié** (exécuté sur la pile réelle, résultat conservé) · **adaptation justifiée** · **partiel** · **non vérifié** · **non développé**. Ce document n'affirme pas que « tout fonctionne » : il dit ce qui a été exécuté, corrigé et démontré, et ce qui reste.

## 1. Résultats exacts des suites

| Suite | Résultat | Durée | Remarque |
|---|---|---|---|
| Contrôles du dépôt avant commit (secrets, en-têtes, types) | OK | — | hook, à chaque commit |
| Unitaires Python : catalog 36 · insights 40 · auth 9 · gateway-auth 23 · repairs 104 · pseudonymisation 14 · **Airflow 54** · assistant 336 | tous réussis | quelques secondes | hook, dernier commit `6267af5` |
| Unitaires JavaScript (client d'API, jetons, back-office, formulaire client) | 24 réussis (hook) ; back-office seul : **49** réussis | — | |
| Contrats OpenAPI / événements | **53** réussis | 12 s | hook |
| JUnit des services Java | réussi | 51 s | hook (commit `660ebc5`) |
| **JUnit du job Flink** (`python scripts/maven_test.py flink-alerts`) | **27** réussis | ~1 min | module autonome |
| Intégration `db` | **144** réussis | 26 s | |
| Intégration `auth` | **77** réussis | 3 min 46 s | |
| Intégration `repairs` | **81** réussis | 16 min 51 s | |
| Intégration `services` | **474** réussis, **10 ignorés** | 30 min 10 s | les 10 ignorés sont les scénarios Stripe (faux serveur et paiement hébergé non activés par défaut) |
| Intégration `assistant` | **116** réussis | 26 min 52 s | |
| Intégration `data` | **77 réussis, 2 échecs** | 29 min 52 s | voir « Écarts » ; après rétablissement des données, `test_flink_alerts.py` rejoué seul : **7/7** ; la suite `data` complète n'a **pas** été relancée depuis |
| Navigateur (Playwright, 204 scénarios) | **201 réussis, 1 échec, 2 ignorés** (deux passes identiques) | 35 min | l'échec : attente d'un test d'alertes (corrigée) ; les 2 ignorés : Stripe ; après correction `admin-alerts.spec.ts` rejoué seul : **4/4** ; la série complète n'a pas été relancée depuis |
| Non rejoué dans ce chantier | tests Kubernetes (`tests/k8s`), deux instances (`tests/replicas`), Android natif, vrai Stripe, iOS | — | hors périmètre touché ; derniers résultats : `docs/rncp-matrix.md` |

### Écarts (ce qui a échoué, pourquoi, ce qui a été fait)
1. **Deux échecs Flink dans `data`** (`test_flink_equals_an_independent_recomputation…` et `test_flink_and_spark_apply_the_same_rule…`) : ma mesure de vélocité avait **effacé les alertes dérivées** de 21 références de test, alors que leurs événements restent dans Kafka ; Flink et le recalcul indépendant divergeaient donc sur ces 21 clés. Ce n'était pas un défaut du job. Correction : réapprovisionnement des 21 références (événements), cohérence rétablie (5 267 alertes actives, égales au recalcul), script de mesure corrigé pour ne plus jamais supprimer de lignes dérivées.
2. **Un échec navigateur** : le test d'alertes demandait « le champ de recherche est-il visible ? » avant la fin de l'affichage et cherchait à tort le bouton de filtres du téléphone ; attente corrigée.
3. Une première mesure de vélocité a été **écartée** : un build Maven tournait en parallèle (le prompt demande de ne pas lancer de charges lourdes ensemble). Les chiffres publiés viennent d'une exécution seule.

## 2. Matrice des exigences

| Fonction ou exigence | Réalisation | Fichiers principaux | Test exécuté | Preuve | Statut | Limite restante |
|---|---|---|---|---|---|---|
| Inventaire réel et état initial | inventaire écrit avant de coder ; cause de la commande n° 113 trouvée (commande réelle hors exécution de test, comptée par des tests qui lisaient toutes les lignes) et corrigée | `docs/inventaire-etat-initial-20261210.md`, tests de graine | `test_real_orders_never_pose_as_seed` | inventaire ; commande 113 supprimée avec l'accord de l'utilisateur | conforme et vérifié | **sauvegarde des données non refaite** dans cette session (retour arrière du code : git ; procédure de sauvegarde et restauration : `scripts/backup_restore_check.py`, dernière preuve du 2026-11-24) |
| Matrice rôles, équipes, abonnements, actions | matrice par rôle et par action ; rôle livreur créé (décision autorisée par le prompt) | `docs/architecture/matrice-roles-et-actions.md`, realm Keycloak | tests de droits livraison, alertes, rapports | matrice | conforme et vérifié | nouveau client Keycloak mobile `reloop-admin-mobile` non exercé sur Android natif |
| Livraison : états, livreurs, affectation suggérée, réaffectation, incidents, preuve | machine d'états Java, API, migration | ADR-031, `DeliveryStateMachine.java`, `DeliveryService.java`, `V4__couriers_and_deliveries.sql` | `test_deliveries` (11), JUnit machine d'états (10), envois simultanés (3), e2e livraisons | ADR-031 | conforme et vérifié | aucun événement de livraison publié sur Kafka ; retours de colis non remis en stock |
| Espace livreur et rubrique Livraisons du back-office | pages web et route livreur | `DeliveriesPage.tsx`, `CourierPage.tsx` | e2e admin-deliveries (2), customer-delivery (3) | e2e | partiel | **web et émulation de taille seulement** : Android natif non vérifié |
| Réparations : besoin par pièce, quantité, urgence, échéance, multi-pièces, couverture | besoins, appariement par pièce, réservations multiples | ADR-032, `V3__repair_needs_and_planning.sql`, `matching.py`, `RepairsPage.tsx` | `test_repair_needs` (7), unitaires repairs (104), intégration `repairs` (81), e2e | ADR-032 | conforme et vérifié | atelier : vue interne existante enrichie, pas de nouvel outil d'atelier |
| Assistants, réceptions, rapports de l'assistant | non modifiés dans leur logique | assistant-service | intégration `assistant` (116) | suite | conforme et vérifié | A7 (extraction de documents scannés) non développé ; Azure/Foundry jamais exécuté |
| Sous-titres de la vidéo, Échap, retour de focus | sous-titres synchronisés, Échap (web), retour Android prévu | `HomeVideo.tsx`, `captions.ts` | e2e customer-home-video (7), unitaires | e2e | partiel | **web vérifié** ; bouton retour d'Android natif non exécuté |
| **Centre d'alertes** : condition distincte du traitement, historique, droits par rôle et par type, dérogation visible | incidents dérivés par la base, API, écran | ADR-033, `V4__alert_incidents_and_notifications.sql`, `alert_service.py`, `AlertsPage.tsx` | `test_alert_center` (15), e2e alertes (4), unitaires | ADR-033 | conforme et vérifié | pas d'escalade vers une autre équipe |
| **E-mails d'équipe** : file transactionnelle, worker, reprises, états explicites, modèles, runbook | outbox + worker + Mailpit | `notifications.py`, `worker.py`, `docs/runbooks/alertes-et-notifications.md` | panne puis retour du serveur d'e-mails, doublons, abonnements | runbook | adaptation justifiée | **capture seulement** (imposée) : le transport SMTP réel n'a jamais été exécuté ; pas d'exactly-once de réception, risque de doublon documenté (état `UNCERTAIN`) |
| **Architecture Lambda** : ADR Lambda/Kappa, contrat de consolidation batch → rapide | instantané batch avec offsets de coupure ; départ exact de Flink ; garde « pas d'instantané, pas de démarrage » | ADR-034, `snapshot.py`, `V5__…sql` | `test_flink_alerts` (7), JUnit (27) | ADR-034, mesure de 3 228 alertes manquantes sans instantané | conforme et vérifié | Kafka garde 7 jours : l'instantané doit être republié après une longue interruption (pas d'alerte automatique) |
| **Job Flink réel**, un moteur propriétaire par règle, mode shadow, bascule auditée | Flink 1.20.2 épinglé par condensat ; écriture par `write_alert` routée par la base | `Backend/data/flink-alerts`, `docker-compose.yml` (profil `flink`) | JUnit 27 ; intégration 7 ; recalcul indépendant (4 994 clés) | ADR-034, runbook Flink | conforme et vérifié pour **la règle de stock bas** | **partiel globalement** : paiements et pic de commandes restent sur Spark ; aucune bascule définitive de propriété décidée ; points de contrôle en volume local, JobManager unique |
| Faille de droits trouvée et corrigée | le rôle des moteurs pouvait modifier la propriété d'une règle (droits par défaut du schéma) | `V5__alert_rule_engines_and_shadow.sql` | `test_an_engine_that_does_not_own_the_rule…` | commit `cfd9ba5` | conforme et vérifié | — |
| Règle de saturation d'entrepôt (90 %) | type d'alerte et droits prévus | `V4`, `alert_rules.py` | — | ADR-033 | **non développé** | aucun moteur ne la produit : la capacité de l'entrepôt n'est pas dans les événements de stock |
| **Rapport hebdomadaire** : DAG, calcul Spark réel, contrôles, révisions, notification unique | lundi 08:00 Europe/Paris, semaine civile terminée, distincte de l'intervalle d'Airflow | ADR-035, `weekly_revenue_report.py`, `weekly_revenue_job.py`, `V6__weekly_revenue_reports.sql` | périodes (15, changements d'heure), définitions (12), recalcul indépendant (2 semaines), concurrence, relance | ADR-035, exemple vérifié | conforme et vérifié | montants **simulés ou en mode test** ; ni HT/TTC ni livraison dans le modèle ; pas de ventilation par catégorie ; pas d'indicateur de livraison |
| Exports PDF, CSV, XLSX relus avant publication, liés à leur exécution | relecture réelle (PDF rendu, XLSX rouvert, CSV réanalysé) | `exports.py`, `verify` | exports (12), refus d'un export corrompu | `docs/evidence/rapport-hebdomadaire-2026-W48-rev2/` | conforme et vérifié | stockés en base (quelques ko) |
| API analytique, écran Rapports (historique, état, consultation, téléchargement, relance autorisée) | API, onglet, DAG de relève | `reports.py`, `WeeklyRevenuePanel.tsx` | e2e (6), intégration (rôles, passerelle, téléchargements) | e2e | conforme et vérifié | téléchargement de fichiers sur le **web** seulement ; Android natif non vérifié |
| **Matrice des 5V mesurée** | script de mesure reproductible | `scripts/measure_5v.py`, `docs/architecture/matrice-5v.md` | exécuté seul, 15 cycles, rafale de 10 000 événements | `docs/evidence/5v-mesures-20261210.json` | conforme et vérifié | dizaines de milliers d'événements, pas de millions ; un poste ; p99 = maximum de 15 mesures |
| Observabilité : jobs Flink, requêtes Spark, DAG Airflow, worker, API | mesures de Flink exposées et déclarées à Prometheus ; Spark et API déjà scrutés | `prometheus.yml`, `docker-compose.yml` | `test_flink_metrics_are_exposed_to_prometheus` | runbook Flink | partiel | **aucune mesure Airflow ni du worker** ; pas de tableau Grafana dédié ; la scrutation effective de Flink par Prometheus n'a pas été vérifiée de bout en bout |
| Séparer alertes métier et alertes techniques (Prometheus/Grafana) avec routage d'équipe | — | — | — | — | **non développé** | |
| Contrats d'événements et de transitions d'alerte | transitions décrites dans l'API (OpenAPI) et l'ADR | `reloop-api.v1.yaml` | contrats (53) | ADR-033 | partiel | les transitions d'alerte ne sont **pas publiées sur Kafka** (pas de contrat d'événement) |
| Schémas d'architecture et de séquence « générés depuis la conception réelle » | schémas dessinés dans les ADR | ADR-033/034/035 | — | ADR | partiel | **non générés automatiquement** depuis le code |
| Preuves RNCP C1.4 et C2.4 | lignes et tableaux mis à jour | `docs/rncp-matrix.md` | `scripts/measure_5v.py` | matrice RNCP | partiel | pas de haute disponibilité ; un seul poste |

## 3. Les 15 scénarios du §13.8

| # | Scénario | Preuve | Statut |
|---|---|---|---|
| 1 | Stock sous le seuil : alerte logique et e-mail reçu par le serveur de capture pour les bons destinataires | `test_alert_center` (ouverture et destinataires) ; mesure : événement → e-mail p50 24,0 s | conforme et vérifié |
| 2 | Événement dupliqué : aucune réouverture, aucun e-mail inutile | `test_alert_center` (doublon) ; Flink : doublon ignoré (JUnit) | conforme et vérifié |
| 3 | Réapprovisionnement : résolution sans modifier l'historique | `test_alert_center` ; `test_flink_alerts` | conforme et vérifié |
| 4 | Réapparition : nouvel incident | `test_alert_center` | conforme et vérifié |
| 5 | Seuil d'entrepôt : exactement 90 % puis plus de 90 % | — | **non développé** |
| 6 | Acquitter, affecter, commenter, différer : droits positifs et négatifs, journal | `test_alert_center`, e2e alertes (4), envois simultanés | conforme et vérifié |
| 7 | Mauvais rôle, autre client ou autre livreur : aucune lecture ni donnée interdite (e-mail, export compris) | alertes (par type), rapports (403, adresses invisibles à l'analyse), livraisons (autre livreur) | conforme et vérifié |
| 8 | Événements tardifs, désordonnés, versions périmées : état cohérent | JUnit Flink (ordre, tardif, doublon périmé) ; tests du pipeline Spark | conforme et vérifié |
| 9 | Arrêt de Spark, Flink, Kafka ou du worker : reprise et résultats contrôlés | arrêt brutal de Spark, panne de Kafka, perte du TaskManager de Flink (11,6 s), panne SMTP | **partiel** : l'arrêt du JobManager de Flink et du processus worker lui-même n'ont pas été testés |
| 10 | SMTP arrêté puis revenu : notifications en attente, reprise bornée | `test_an_smtp_outage_neither_blocks_the_engine_nor_loses_the_notification` | conforme et vérifié |
| 11 | Batch et streaming couvrent les mêmes ventes : aucune somme doublée | réconciliation batch/streaming ; rapport = recalcul indépendant | conforme et vérifié |
| 12 | Correction tardive : vue consolidée et rapport révisés | révision numérotée avec e-mail de correction exercée sur des données réelles (règle de calcul corrigée) ; publication par révisions testée en base | **partiel** : pas d'événement de correction injecté de bout en bout |
| 13 | Rapport hebdomadaire vérifié par un calcul indépendant : bornes, remboursements, devises | bornes et changements d'heure ; recalcul indépendant de deux semaines réelles ; devises multiples en test unitaire | **partiel** : les deux semaines publiées n'ont **aucun remboursement** ; ce chemin n'est exercé qu'en unitaire |
| 14 | Relance du DAG : résultats reproductibles, pas de notification répétée | `test_a_rerun_of_the_same_week_creates_no_duplicate_and_sends_no_new_email`, six demandes simultanées | conforme et vérifié |
| 15 | Échec d'une étape qualité ou d'un export : pas de faux rapport, pas de faux e-mail de succès | refus d'un export corrompu (unitaire) ; la notification dépend de façon transitive de la relecture (test de graphe du DAG) | **partiel** : aucun échec injecté dans une exécution réelle d'Airflow |

## 4. Défauts réels trouvés et corrigés pendant ce chantier
- Sans instantané batch, Flink calculait un stock faux (Kafka ne garde que 7 jours) : 3 228 alertes manquantes mesurées → contrat de consolidation.
- Le rôle d'écriture des moteurs pouvait s'attribuer la propriété d'une règle (droits par défaut du schéma) → droits retirés, test.
- Numéros de commande réutilisés après remise à zéro de la base (475 sur 1 119) : un rapport faux (ventes sous-évaluées de 85 %) → jointure datée, révision 2 avec e-mail de correction.
- La décision d'envoyer un e-mail de rapport dépendait d'une valeur transmise entre tâches : une reprise pouvait sauter la notification d'une révision → décision prise sur l'état en base.
- Journaux Docker illisibles après un disque plein ; socket périmé du moteur de secrets ; incohérence de données créée par un nettoyage de mesure (voir « Écarts »).
- Générateur de test à graine fixe : mêmes `event_id` d'une exécution à l'autre (cause d'un écart Spark/Flink) : **constaté, non corrigé** (les tests de chaos comptent des quantités exactes).

## 5. Ce qui reste (limites assumées)
Déplacement du disque virtuel de Docker de C: vers D: (approuvé, **non fait** : l'accès au bureau n'a pas été validé) ; vrai Stripe, iOS, tablette physique, Android natif pour les nouveaux écrans ; transport SMTP réel ; règles de fenêtre sur Flink ; saturation d'entrepôt ; observabilité d'Airflow et du worker ; séparation des alertes métier et techniques ; ventilation du chiffre d'affaires par catégorie ; indicateurs de livraison dans le pipeline ; haute disponibilité de Flink ; suite `data` complète et série navigateur complète non rejouées après les correctifs.

## 6. Commits
`fc9ed5e` livraison et réparations · `f56cc94` centre d'alertes et e-mails · `cfd9ba5` Flink, instantané batch, propriété des règles · `8f2fee7` rapport hebdomadaire · `660ebc5` matrice des 5V, RNCP, guide · `6267af5` correctifs de la régression finale.

## 7. Commandes de rejeu
```powershell
docker compose --profile core --profile data --profile observability up -d
docker compose --profile core --profile data --profile orchestration up -d airflow-scheduler airflow-webserver
docker compose --profile core --profile data --profile batch run --rm spark-snapshot
docker compose --profile core --profile data --profile flink up -d flink-jobmanager flink-taskmanager
python scripts/run_tests.py --level static,unit,contract
python scripts/maven_test.py flink-alerts
.venv\Scripts\python.exe -m pytest tests/integration/<db|auth|repairs|services|assistant|data> -q -p no:cacheprovider
npm run export:web -w @reloop/customer ; npm run export:web -w @reloop/admin ; npm run e2e -- --reporter=line
.venv\Scripts\python.exe scripts/measure_5v.py all --runs 15 --burst 10000 --json docs/evidence/5v-mesures-AAAAMMJJ.json
```
Les suites d'intégration se lancent **une à une** (jamais en parallèle) ; la mesure de vélocité exige un poste sans autre charge. Preuves et exemples : `docs/evidence/5v-mesures-20261210.json`, `docs/evidence/rapport-hebdomadaire-2026-W48-rev2/` (PDF, XLSX, CSV, empreintes, aperçu).
