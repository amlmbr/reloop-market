# observability : métriques, traces, tableaux de bord et alertes techniques

**Rôle** : voir ce que fait la plateforme et être prévenu quand elle se dégrade. Profil Compose `observability`.

| Dossier | Contenu |
|---|---|
| `prometheus/` | `prometheus.yml` (cibles : services Java et Python, passerelle, Kafka, Spark, MinIO, Flink, **worker de notifications**, **Airflow via StatsD**) ; `statsd-airflow-mapping.yml` |
| `grafana/dashboards/` | `reloop-services.json` (services), `reloop-data.json` (flux de données), `reloop-operations.json` (**worker, Airflow, Flink**) |
| `grafana/provisioning/` | sources de données, tableaux de bord et **règles d'alerte techniques** (`alerting/rules.yml`) avec points de contact par équipe (`contact-points.yml`) |
| `otel/` et `tempo/` | collecteur OpenTelemetry et stockage des traces (actifs avec `OTEL_ENABLED=true`) |
| `tools/gen_dashboards.py` | génère les tableaux de bord de base |

## Deux circuits d'alerte, jamais mélangés (ADR-037)
- **Techniques** (worker, Airflow, Flink, pipeline, services) : règles Grafana `kind=technical` avec `team=platform` ou `team=data` → e-mails `[TECHNIQUE · …]` vers deux adresses de démonstration reçues par le serveur de **capture** (http://127.0.0.1:18025). Aucun envoi réel.
- **Métier** (stock bas, saturation d'entrepôt, paiements, commandes) : centre d'alertes du back-office (`insights-service`), jamais Grafana.

## Adresses
Prometheus http://localhost:19090 · Grafana http://localhost:13000 (identifiants dans `.env`).

## Tester
```bash
.venv/Scripts/python -m pytest tests/integration/data/test_observability.py tests/integration/data/test_technical_alerts.py -q -p no:cacheprovider
```
Voir ADR-009, ADR-037, `docs/runbooks/alertes-et-notifications.md`.
