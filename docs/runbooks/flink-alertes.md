# Runbook — job Flink des alertes de stock et consolidation Lambda

Décision de référence : [ADR-034](../adr/ADR-034-architecture-lambda-flink-et-consolidation.md). Ce document se limite à l'exploitation. Le profil `flink` est **optionnel** (environ 2,8 Go de mémoire réservée) : ne le lancer que pour travailler sur ce moteur, jamais en même temps qu'une autre charge lourde.

## Ordre de démarrage (important)
1. **Publier l'instantané batch** (couche batch, une à deux minutes) :
   ```powershell
   docker compose --profile core --profile data --profile batch run --rm spark-snapshot
   ```
   La sortie se termine par une ligne `RAPPORT {…}` : identifiant, version de `curated`, offsets de coupure, nombre de clés. Un code de sortie non nul veut dire « aucun instantané publié » (couche batch en retard ou topic vide) : le job Flink refusera alors de démarrer.
2. **Démarrer Flink** :
   ```powershell
   docker compose --profile core --profile data --profile flink up -d flink-jobmanager flink-taskmanager
   ```
   Interface : http://127.0.0.1:18082 (variable `FLINK_UI_PORT`). Le job `reloop-flink-low-stock` doit passer à `RUNNING`.

## Quand republier l'instantané
- **Toujours** après une longue interruption : si les offsets de coupure ont expiré (rétention Kafka de 7 jours par défaut), Flink s'arrête avec une erreur d'offset hors plage. C'est voulu : il ne saute jamais d'événements en silence.
- Après une reconstruction volontaire de l'état de Flink (volume `flink-state` supprimé, conteneur JobManager recréé sans point de contrôle).

## Mode shadow et bascule de propriété
Par défaut Spark est propriétaire de `LOW_STOCK` ; Flink écrit en **shadow** (table `analytics.alerts_shadow`) sans incident ni e-mail.

Comparer les deux moteurs :
```sql
SELECT agreement, count(*) FROM analytics.alert_engine_comparison WHERE alert_type = 'LOW_STOCK' GROUP BY 1;
```
`MATCH` est l'accord ; `ONLY_OWNER`, `ONLY_SHADOW`, `DIFFERENT_STATE` ou `DIFFERENT_SEVERITY` sont à expliquer avant toute bascule.

Basculer (décision d'exploitation, motif obligatoire, réservé au propriétaire du schéma) :
```sql
SELECT analytics.set_alert_rule_engine('LOW_STOCK', 'FLINK', 'votre.nom', 'motif de la bascule');
```
Retour arrière : même appel avec `'SPARK'`. L'historique est dans `analytics.alert_rule_engine_changes`. Les moteurs eux-mêmes n'ont **aucun** droit de modifier la propriété (testé).

## Surveillance
- Interface Flink : état du job, points de contrôle, redémarrages.
- Mesures Prometheus (port 9249 de chaque conteneur Flink, déjà déclaré dans `Backend/observability/prometheus/prometheus.yml`) : `alerts_active_emitted`, `alerts_resolved_emitted`, `duplicate_events`, `malformed_events`, `ignored_events`, `baseline_loads`.
- Journaux : `docker compose logs flink-jobmanager flink-taskmanager`. Les événements illisibles sont comptés et journalisés une fois sur cent, **sans leur contenu**.

## Pannes courantes
| Symptôme | Cause probable | Action |
|---|---|---|
| Le job s'arrête au démarrage : « aucun instantané de stock publié » | instantané absent | étape 1 ci-dessus |
| Erreur d'offset hors plage | instantané plus vieux que la rétention Kafka | republier l'instantané, redémarrer le job |
| Job en `RESTARTING` en boucle | TaskManager arrêté ou base PostgreSQL injoignable | `docker compose ps`, relancer le service concerné ; le job reprend seul au dernier point de contrôle |
| Résultat shadow vide | job non démarré ou instantané vide | état du job ; `SELECT * FROM analytics.stock_snapshot_meta` |
| Écart persistant avec Spark sur une clé | événements différents vus par les deux moteurs (par exemple un `event_id` réutilisé pour deux références, déduplication globale chez Spark et par clé chez Flink) | comparer `raw`, `curated` et Kafka pour cette clé ; **le batch fait foi** |

## Limites connues
- Seule la règle de stock bas est portée sur Flink.
- Points de contrôle dans un volume local, pas de haute disponibilité du JobManager : sa perte entraîne un rejeu depuis l'instantané (résultat identique, écritures idempotentes).
- Le dédoublonnage de Flink est borné à 24 h.
