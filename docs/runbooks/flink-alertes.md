# Runbook — job Flink des alertes de stock et consolidation Lambda

Décision de référence : [ADR-034](../adr/ADR-034-architecture-lambda-flink-et-consolidation.md) (amendement du 2026-12-11). **Depuis cet amendement, Flink est propriétaire de la règle `LOW_STOCK`** : le profil `flink` doit donc tourner avec la pile de données, sinon aucune alerte de stock bas n'est ouverte (Spark écrit alors en shadow). Il consomme environ 2,8 Go de mémoire réservée.

## Démarrage complet de la pile (tous profils utiles à ce chantier)
```powershell
docker compose --profile core --profile data --profile observability --profile orchestration --profile batch --profile flink up -d
```
- `observability` : Prometheus, Grafana (règles techniques par équipe), exporteurs ; `orchestration` : Airflow et le collecteur StatsD ; `flink` : JobManager et TaskManager ; `batch` : les jobs à la demande (`spark-snapshot`, `spark-batch`), qui ne démarrent pas seuls.
- Premier démarrage ou instantané absent : publier l'instantané **avant** (étape 1 ci-dessous), sinon le JobManager refuse de démarrer.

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

## Propriétaire de chaque règle, mode shadow et bascule
Chaque règle a un **propriétaire explicite** (équipe responsable, moteurs éligibles, moteur de repli ; table `analytics.alert_rule_ownership`) :
```sql
SELECT o.alert_type, e.owner_engine AS moteur_actuel, o.responsible_team, o.eligible_engines, o.fallback_engine FROM analytics.alert_rule_ownership o JOIN analytics.alert_rule_engines e USING (alert_type);
```
État actuel : `LOW_STOCK` → **Flink** ; `WAREHOUSE_SATURATION`, `PAYMENT_FAILURE`, `ORDER_SPIKE` → Spark (seul moteur éligible). Le moteur qui n'est pas propriétaire écrit en **shadow** (`analytics.alerts_shadow`), sans incident ni e-mail.

Comparer les deux moteurs (significatif **avant** une bascule ; après, la trace de l'autre moteur ne se remplit qu'au fil de ses nouveaux événements ; depuis V10, la trace de chaque moteur est tenue à jour même quand il est propriétaire, donc un retour d'urgence puis un retour n'est plus refusé à tort) :
```sql
SELECT agreement, count(*) FROM analytics.alert_engine_comparison WHERE alert_type = 'LOW_STOCK' GROUP BY 1;
```
`MATCH` est l'accord ; `ONLY_OWNER`, `ONLY_SHADOW`, `DIFFERENT_STATE` ou `DIFFERENT_SEVERITY` sont à expliquer. La base **refuse** une bascule vers un moteur autre que le repli si plus de 0,1 % des clés sont en désaccord, ou si le moteur n'est pas éligible, ou si la règle n'a pas de propriétaire explicite.

Basculer (décision d'exploitation, acteur et motif obligatoires, réservé au propriétaire du schéma) :
```powershell
docker compose exec -T postgres psql -U postgres -d reloop -c "SET search_path = analytics" -c "SELECT set_alert_rule_engine('LOW_STOCK', 'FLINK', 'votre.nom', 'motif de la bascule')"
```
**Retour arrière d'urgence** (jamais bloqué, immédiat, sans redéploiement) : même appel avec `'SPARK'`. L'historique est dans `analytics.alert_rule_engine_changes`. Les moteurs n'ont **aucun** droit de modifier la propriété (testé).

## Panne et redémarrage
- **TaskManager perdu** : le job reprend seul au dernier point de contrôle (testé).
- **JobManager perdu** : Docker ne relance pas un conteneur arrêté à la main ; redémarrer avec `docker compose --profile core --profile data --profile flink up -d flink-jobmanager`. Le script `start-job.sh` **reprend depuis le dernier point de contrôle complet** (journal : `REPRISE depuis le point de contrôle …`) : pas de rejeu, pas d'incident ni d'e-mail en double (testé par un vrai `docker kill`). Une règle technique prévient l'équipe données si un job qui tournait s'arrête.
- **Démarrage à froid** (journal : `DEMARRAGE A FROID`) : volume `flink-state` supprimé, `FLINK_RESTORE=false`, ou nouvel instantané à appliquer. Il **rejoue l'historique** : propriétaire, Flink réémettrait d'anciennes alertes. Procédure : (1) `set_alert_rule_engine('LOW_STOCK','SPARK', …)` (avec `SET search_path = analytics` comme ci-dessus) ; (2) republier l'instantané ; (3) démarrer Flink à froid, le laisser rejouer en shadow ; (4) vérifier l'accord ci-dessus ; (5) rebasculer vers `'FLINK'`.

## Consolidation des vues provisoires (batch)
```powershell
docker compose --profile core --profile data --profile batch run --rm spark-batch                       # rapport en lecture seule
$env:CONSOLIDATE_APPLY = "true"; docker compose --profile core --profile data --profile batch run --rm spark-batch   # le batch fait foi : insère et corrige (ne supprime jamais)
```
Le rapport (`RAPPORT {…}`) chiffre `stock_missing`, `stock_extra`, `stock_different` ; le code de sortie est non nul s'il reste un écart non corrigé.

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
| Bascule refusée (« accord insuffisant ») | désaccord réel, ou trace incomplète d'un moteur (avant V10 : copie shadow périmée du moteur qui avait été propriétaire) | **conserver la liste avant toute action** : `SELECT agreement, alert_key, owner_active, shadow_active FROM analytics.alert_engine_comparison WHERE alert_type = 'LOW_STOCK' AND agreement <> 'MATCH' ORDER BY 1, 2` ; comparer avec les événements Kafka et `curated` de ces clés ; un démarrage à froid réécrit la trace mais ne corrige aucune cause |

## Limites connues
- Seule la règle de stock bas est portée sur Flink.
- Points de contrôle dans un volume local, pas de haute disponibilité du JobManager : sa perte exige un redémarrage manuel (reprise depuis le point de contrôle, sans rejeu). Fenêtre résiduelle : les transitions des ~10 dernières secondes avant la panne peuvent être réécrites.
- Le dédoublonnage de Flink est borné à 24 h.
