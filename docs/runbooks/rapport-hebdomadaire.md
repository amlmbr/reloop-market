# Runbook — rapport hebdomadaire du chiffre d'affaires

Décision de référence : [ADR-035](../adr/ADR-035-rapport-hebdomadaire-du-chiffre-d-affaires.md). Ce document se limite à l'exploitation.

## Démarrage
Le rapport exige Airflow (profil `orchestration`), Spark/MinIO/Kafka et PostgreSQL (profils `core` et `data`), et Mailpit pour les e-mails de capture :
```powershell
docker compose --profile core --profile data --profile orchestration up -d
```
Interface Airflow : http://127.0.0.1:18085 (locale, sans authentification, ne jamais l'exposer). Deux DAG : `reloop_weekly_revenue_report` (lundi 08:00 heure de Paris) et `reloop_weekly_revenue_requests` (relève des demandes de relance, chaque minute). L'image d'Airflow embarque Java, PySpark et les dépendances Spark résolues à la construction : la première construction est longue.

## Où consulter
Back-office → **Rapports** → onglet « Chiffre d'affaires hebdomadaire » (administration et analyse). Mêmes données par l'API : `GET /v1/reports/weekly-revenue`.

## Relancer une semaine
- Écran : choisir une semaine terminée puis « Relancer le rapport » (administration). La demande est visible dans « Demandes récentes » jusqu'à son résultat : *Rapport créé*, *Révision créée* ou *Mêmes chiffres*.
- Une semaine en cours est refusée. Deux demandes pour la même semaine ne lancent qu'un calcul.
- En ligne de commande : `docker exec reloop-market-airflow-scheduler-1 airflow dags trigger reloop_weekly_revenue_report --conf '{"week_start":"2026-11-23"}'`.
- **Ne jamais utiliser `airflow dags test` pendant que l'ordonnanceur tourne** : l'exécution de test est aussi prise en charge par l'ordonnanceur et deux calculs courent en parallèle sur la même exécution.

## Destinataires des e-mails
Aucun par défaut. Les définir à chaud (sans redéploiement) :
```powershell
docker exec reloop-market-airflow-scheduler-1 airflow variables set reloop_report_recipients "adresse1@domaine,adresse2@domaine"
```
ou par la variable d'environnement `REPORT_RECIPIENTS` du service. Transport : `REPORT_NOTIFY_TRANSPORT=capture` (défaut, Mailpit sur http://127.0.0.1:18025) ou `smtp` (serveur réel : `REPORT_SMTP_HOST`, port, STARTTLS, identifiants fournis par l'exploitant). Un transport réel refuse les adresses de démonstration `@reloop.example`. Sans destinataire, l'état « Aucun destinataire configuré » est enregistré et rien n'est envoyé.

## Lire un rapport
Identité (période, fuseau, révision, exécution, version de `curated`, fraîcheur), chiffres, comparaison, jours, qualité, pilotage, conventions et limites. Une **anomalie de rapprochement** (par exemple « paiements sans création de commande ») est un constat, pas une erreur du calcul : elle est comptée et jamais écartée en silence.

## Pannes courantes
| Symptôme | Cause probable | Action |
|---|---|---|
| Demande restée « En attente » | DAG de relève en pause ou ordonnanceur arrêté | `airflow dags list` ; `airflow dags unpause reloop_weekly_revenue_requests` |
| Demande « Échec » | calcul Spark ou contrôle en échec | journal de la tâche dans Airflow (`compute` ou `controls`) ; la cause est dans l'issue de la demande |
| Calcul qui échoue à la lecture de `curated` | MinIO ou identifiants du pipeline | `docker compose ps minio` ; variables `S3_*` de l'ordonnanceur |
| Notification en échec | serveur d'e-mails injoignable | l'état est `FAILED`, la tâche est retentée ; le rapport reste publié |
| Chiffres différents d'une relance à l'autre | corrections tardives de données (événements en retard) | normal : une révision numérotée est créée, avec l'écart |
| Mémoire de l'ordonnanceur à saturation | calcul Spark (limite 3,2 Go) | ne pas lancer deux calculs en parallèle ; une exécution à la fois (configuré) |

## Incidents rejoués et vérifiés (2026-12-11)
- **Échec d'export** : si la tâche `make_exports` échoue (base, droit, bibliothèque), la tâche est reprise une fois après 2 minutes ; si elle échoue encore, la demande passe à `FAILED`, **aucun e-mail de succès** n'est envoyé, et l'équipe données reçoit l'alerte technique « Tâche Airflow en échec ». Après correction de la cause, relancer la même demande (écran ou API) : elle aboutit.
- **Correction tardive** : un événement arrivé après la publication, daté dans la semaine, donne une **révision supplémentaire** (détail dans `change_summary`) et un seul e-mail de correction par destinataire ; sans changement, rien n'est publié ni envoyé.
- **Rattachement paiement/commande** : identification durable d'abord, règle de date en secours, jamais d'exclusion ; compteurs dans le rapport (ADR-035).
