# flink-alerts : job Flink de l'alerte de stock bas

**Rôle** : recalcule en continu le niveau de stock de chaque (référence, entrepôt) depuis Kafka et écrit les alertes `LOW_STOCK` (seuil réglable par `LOW_STOCK_UNITS`). **Propriétaire actuel de cette règle** dans la base de développement (ADR-034) ; Spark écrit la même règle en *shadow*. Sur une base neuve, Spark est propriétaire par défaut : la bascule est une décision d'exploitation.

| | |
|---|---|
| Technologie | Java (cible 17), Flink 1.20.2 en image épinglée, module Maven **autonome** (hors Spring) |
| Profil Compose | `flink` (`flink-jobmanager`, `flink-taskmanager`) ; interface http://127.0.0.1:18082 ; environ 2,8 Go |
| Entrée | topic Kafka `reloop.inventory.events` ; niveau de départ : instantané batch (`stock_snapshot*`) |
| Sortie | procédure SQL `write_alert_p`, qui **route** vers `alerts` (propriétaire) ou `alerts_shadow` |

## Vue d'ensemble
**Pourquoi Flink à côté de Spark** : l'alerte de stock bas est un calcul **à état** (niveau courant de chaque référence et entrepôt) avec point de reprise : Flink y est naturel. Un seul moteur est **propriétaire** de chaque alerte (Flink ou Spark) ; l'autre tourne en *shadow* et un garde-fou compare les deux avant toute bascule.

## Fichiers
`src/main/java/com/reloop/flink/` : `StockAlertJob` (assemblage), `LowStockFunction` (état par clé, dédoublonnage 24 h), `LowStockRule` (la règle), `SnapshotRepository` et `BaselineProvider` (niveau de départ), `StockEventParser`. `start-job.sh` : démarrage du JobManager.

## Démarrage et reprise
`start-job.sh` **reprend depuis le dernier point de contrôle complet** s'il en existe un (journal `REPRISE depuis …`), sinon démarre **à froid** depuis l'instantané (`DEMARRAGE A FROID`). Sans cela, un JobManager redémarré rejouait l'historique et créait des incidents et notifications en double (mesuré). `FLINK_RESTORE=false` force le démarrage à froid : à faire **en mode shadow** (procédure : `docs/runbooks/flink-alertes.md`). Docker ne relance pas un conteneur tué à la main : redémarrer le JobManager soi-même.

## Lancer et tester
```bash
docker compose --profile core --profile data --profile batch run --rm spark-snapshot      # instantané (avant un démarrage à froid)
docker compose --profile core --profile data --profile flink up -d flink-jobmanager flink-taskmanager
python scripts/maven_test.py flink-alerts                                                  # 27 tests JUnit (dans Docker)
.venv/Scripts/python -m pytest tests/integration/data/test_flink_alerts.py tests/integration/data/test_flink_resilience.py -q -p no:cacheprovider
```

## Voir aussi
ADR-034 (Lambda, propriété des règles), ADR-037 (supervision), `docs/runbooks/flink-alertes.md`.
