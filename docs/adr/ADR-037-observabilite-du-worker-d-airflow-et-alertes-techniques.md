# ADR-037 — Observabilité du worker de notifications et d'Airflow ; alertes techniques distinctes des alertes métier

Statut : acceptée, 2026-12-11. **Réalisé et vérifié** pour le worker et Airflow ; Flink est supervisé par une règle dédiée (vérifiée par lecture de la configuration chargée, panne réelle du JobManager testée séparément).

## Deux circuits, jamais mélangés
| | Alertes **métier** | Alertes **techniques** |
|---|---|---|
| Objet | stock bas, saturation d'entrepôt, échecs de paiement, pic de commandes | worker de notifications, Airflow, Flink, pipeline, services |
| Où elles vivent | **centre d'alertes** du back-office (ADR-033) : incidents, traitement, historique | **Grafana** (règles étiquetées `kind=technical`), tableau de bord « Exploitation » |
| Qui les reçoit | abonnements d'équipe de l'application (logistique, ventes, administration…) | deux équipes : `platform` → `plateforme@reloop.example`, `data` → `donnees@reloop.example` |
| Transport | worker → serveur de **capture** (Mailpit) | Grafana → serveur de **capture** (Mailpit) |

Une alerte technique n'entre **jamais** dans le centre d'alertes (testé : aucun incident `worker`/`airflow`/`flink`), et aucune règle de la supervision n'a de titre métier (testé). Les adresses sont des adresses de démonstration en `@reloop.example`, reçues uniquement par le serveur de capture ; aucun envoi réel.

## Worker de notifications
Le worker expose ses mesures sur le port 9110 (réseau Compose seulement) : profondeur de la file par état (`PENDING`, `SENDING`, `SENT`, `FAILED`, `UNCERTAIN`, `SKIPPED`), **âge du plus ancien message à envoyer**, issues d'envoi (envoyé, à retenter, échec définitif, ignoré), horodatage du **dernier tour réussi**, tours en échec, transport configuré ou non. Aucune adresse ni contenu de message n'est exposé. Son contrôle de santé Docker lit ce même port (il était désactivé : le worker n'écoutait rien).

Règles : worker arrêté (30 s), file qui vieillit (> 10 min), aucun tour réussi depuis 2 min (worker vivant mais base injoignable), échec définitif d'envoi.

## Airflow
Airflow émet nativement ses mesures StatsD ; un collecteur `prom/statsd-exporter` (version et condensat **épinglés**, profil `orchestration`) les convertit pour Prometheus, avec un fichier de correspondance versionné. Règles : battement de l'ordonnanceur absent, tâche en échec, fichier de DAG illisible.

## Flink
Règle « un job tournait dans les 2 dernières heures et plus aucun ne tourne » : elle couvre la panne du JobManager ou du job sans fausse alerte quand le profil Flink n'a jamais été démarré (une mesure absente ne vaut pas panne).

## Pièges rencontrés (mesurés)
- Un compteur qui apparaît pour la première fois à 1 est **invisible** pour `increase()` : les compteurs d'envoi sont créés à 0, et la règle Airflow compare à la valeur d'il y a 15 minutes (0 si la série n'existait pas).
- Un `:` non guillemeté dans un résumé YAML empêchait Grafana de démarrer (le service entier tombe) : tous les résumés sont guillemetés et un test charge les fichiers.
- Toutes les règles, y compris les cinq d'origine, portent maintenant `kind=technical` et une équipe.

## Vérifié
- `tests/integration/data/test_technical_alerts.py` : cibles Prometheus `up`, mesures présentes, **toutes** les règles techniques et routées ; **panne réelle du worker** : conteneur arrêté, alerte métier survenue pendant la panne → sa notification reste **en file** (aucun e-mail, aucune perte), l'équipe plateforme reçoit l'e-mail technique `[TECHNIQUE · plateforme] Worker de notifications arrêté`, au redémarrage la notification métier part **une seule fois** ;
- `tests/integration/data/test_weekly_report_incidents.py` : échec réel d'une tâche Airflow → alerte `[TECHNIQUE · données]` reçue.

## Limites
- Les e-mails des équipes sont des adresses de démonstration : aucune adresse réelle n'est configurée (NOT_CONFIGURED pour un vrai relais).
- Alertmanager n'est pas utilisé : le routage par équipe est celui des politiques de notification de Grafana ; pas d'escalade ni de rotation d'astreinte.
- Les règles `Job Flink arrêté` et `Ordonnanceur sans battement` ne sont déclenchées en vrai que par la panne correspondante ; seule la panne du worker est rejouée dans la suite de tests.
