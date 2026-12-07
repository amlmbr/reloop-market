# Runbook — plateforme de données et observabilité (incrément 4)

Décisions : [ADR-007](../adr/ADR-007-streaming-semantics.md) (garanties), [ADR-008](../adr/ADR-008-object-storage.md) (MinIO), [ADR-009](../adr/ADR-009-observability.md) (observabilité).
Architecture et lignage : [data-platform.md](../architecture/data-platform.md), catalogue généré : [data-catalog.md](../architecture/data-catalog.md).

## Démarrer
```bash
python scripts/setup.py                                            # complète .env (secrets Kafka/MinIO/Grafana/analytics générés localement)
docker compose --profile core --profile data up -d                 # + Kafka, MinIO, relais d'outbox, Spark, insights-service
docker compose --profile core --profile data --profile observability up -d   # + Prometheus, Grafana, OpenTelemetry, Tempo, kafka-exporter
```
**Toujours passer `core` avec `data`** (les dépendances d'amorçage de la base sont dans `core`). Premier démarrage : construction de MinIO depuis les sources (~5 min) et de l'image Spark (~5 min, dépendances résolues une fois).
`OTEL_ENABLED=true` dans `.env` (puis recréer les services Java) active les traces.

| Interface | URL | Accès |
|---|---|---|
| Grafana | http://localhost:13000 | `GRAFANA_ADMIN_USER` / `GRAFANA_ADMIN_PASSWORD` de `.env` |
| Prometheus | http://localhost:19090 | sans authentification (local) |
| MinIO (console) | http://localhost:19001 | `MINIO_ROOT_USER` / `MINIO_ROOT_PASSWORD` |
| Spark UI | http://localhost:14040 | — |
| insights-service | http://localhost:8005 (direct) ou `/v1/dashboard/*`, `/v1/alerts` via la gateway | jeton Keycloak, rôles admin / catalog_manager / analyst / logistics |

## Comment ça circule
`outbox_events` (3 services) → **relais** → Kafka `reloop.{orders,inventory,payments}.events` → Spark : `raw` → `staging` (+ `quarantine`) → `curated` (dédupliqué) → `consumption` + PostgreSQL `analytics` → **insights-service** → gateway → back-office.
Premier démarrage : le relais publie les 566 événements du jeu de démonstration (marqués `payload.synthetic`) puis chaque événement réel.

## Rejouer une démonstration
```bash
python Backend/data-platform/event-generator/generate.py --scenario chaos --orders 40     # doublons + tardifs + invalides ; imprime le décompte attendu
python Backend/data-platform/event-generator/generate.py --scenario peak --orders 40      # rafale -> alerte ORDER_SPIKE
python Backend/data-platform/event-generator/generate.py --scenario declines --orders 8   # refus -> alerte PAYMENT_FAILURE
python Backend/data-platform/event-generator/generate.py --scenario lowstock              # stock bas -> alerte LOW_STOCK ; puis : --scenario restock --product <id>
```
Sans `--seed`, deux exécutions ne produisent jamais les mêmes `event_id` (sinon le pipeline les écarterait comme doublons).
Remise à zéro complète (Kafka, MinIO, analytics ; conserve les données métier) : `python scripts/reset_data_platform.py --yes`.

## Démonstrations de panne et de reprise (testées)
| Panne | Commande | Résultat attendu |
|---|---|---|
| Arrêt brutal du pipeline | `docker kill reloop-market-spark-streaming-1` puis publier des événements | redémarrage automatique, reprise au checkpoint : **ni perte ni doublon** |
| Kafka arrêté | `docker stop reloop-market-kafka-1`, créer des commandes, `docker start …` | les commandes aboutissent ; les événements attendent dans l'outbox, puis sont publiés une seule fois |
| Service arrêté | `docker stop reloop-market-payment-service-1` | `up == 0` dans Prometheus, alerte Grafana « Service hors service » ; résolue au redémarrage |

## Batch, catalogue, voyage dans le temps
```bash
docker compose --profile core --profile data --profile batch run --rm spark-batch   # réconciliation batch vs streaming (ligne RAPPORT)
python Backend/data-platform/catalog/gen_catalog.py                                          # régénère docs/architecture/data-catalog.md
```
Voyage dans le temps : `DeltaTable('s3://curated/events', version=N)` (Python) ou `option('versionAsOf', N)` (Spark).

## Tests
```bash
.venv/Scripts/python -m pytest tests/integration/data -q       # pipeline, API insights, observabilité (~15 min ; inclut arrêts de conteneurs)
(cd Backend/services/insights-service && ../../.venv/Scripts/python -m pytest -q)   # 17 tests unitaires
```
Les tests des services Java (`tests/integration/services`) exigent aussi le profil `data` (le contrat inclut insights-service).

## Dépannage
- `docker compose` « depends on undefined service » : oubli de `--profile core`.
- Les rubriques Kafka disparaissent à la recréation du conteneur : `KAFKA_LOG_DIRS=/var/lib/kafka/data` est indispensable (déjà fixé).
- Client Kafka sur Windows : utiliser `127.0.0.1:19092` et non `localhost` (résolution IPv6 d'abord, port publié en IPv4 seulement).
- Spark ne démarre pas / redémarre en boucle : `docker compose logs spark-streaming | grep -E "ERROR|Exception"`. Une requête qui échoue arrête le programme, volontairement (redémarrage + reprise).
- Image MinIO introuvable : normal, elle est compilée localement (ADR-008).
- Métriques Spark vides sur `/metrics/prometheus` : l'URL exige la barre finale (`/metrics/prometheus/`).

## Limites connues
Un seul courtier Kafka, PLAINTEXT, Spark en mode local, MinIO non maintenu en amont, alertes Grafana sans canal de notification, catalogue non tracé,
indicateurs et pipeline **non testés en charge**. Les tests de services (`tests/integration/services`) injectent des commandes réelles dans le pipeline : après plusieurs exécutions,
les agrégats `analytics` contiennent ces événements de test (l'outbox des services est purgée par les tests, pas Kafka ni Delta) ; `reset_data_platform.py` remet l'analytique d'équerre.
