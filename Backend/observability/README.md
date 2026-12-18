# observability : métriques, traces, tableaux de bord et alertes techniques

**Rôle** : voir ce que fait la plateforme et être prévenu quand elle se dégrade. Profil Compose `observability`.

| Dossier | Contenu |
|---|---|
| `prometheus/` | `prometheus.yml` (cibles : services Java et Python, passerelle, Kafka, Spark, MinIO, Flink, **worker de notifications**, **Airflow via StatsD**) ; `statsd-airflow-mapping.yml` |
| `grafana/dashboards/` | `reloop-services.json` (services), `reloop-data.json` (flux de données), `reloop-operations.json` (**worker, Airflow, Flink**) |
| `grafana/provisioning/` | sources de données, tableaux de bord et **règles d'alerte techniques** (`alerting/rules.yml`) avec points de contact par équipe (`contact-points.yml`) |
| `otel/` et `tempo/` | collecteur OpenTelemetry et stockage des traces (actifs avec `OTEL_ENABLED=true`) |
| `tools/gen_dashboards.py` | génère les tableaux de bord de base |

## Vue d'ensemble
![Tableaux de bord](../../docs/assets/observabilite/grafana-tableaux-de-bord.png)

| Outil | Rôle |
|---|---|
| **Prometheus** | collecte **21 cibles** toutes les 10 s : services Java (Micrometer) et Python (`prometheus_client`), passerelle, Kafka, Spark, Flink, Airflow (StatsD), MinIO, Keycloak, assistant, **ressources des conteneurs** |
| **Grafana** | **5 tableaux de bord** (santé des services, flux de données, exploitation, **communications entre services et assistant**, **ressources consommées**) et **14 règles d'alerte technique** envoyées par e-mail (boîte de capture Mailpit) |
| **OpenTelemetry + Tempo** | traces distribuées (activées par `OTEL_ENABLED=true`) |
| **docker-stats** | exportateur maison : processeur, mémoire, réseau et disque **par conteneur** (cAdvisor ne reconnaît pas les conteneurs de Docker Desktop), lu par un mandataire Docker en **lecture seule** |

**Pourquoi cette pile** : standard de fait, sans licence, et chaque service expose ses mesures sans dépendre d'un agent propriétaire. **Communications entre services** : appels sortants par liaison (commandes → catalogue / stock / paiement, réparations → stock, assistant → API), échecs, durée, disjoncteurs ; l'alerte « Communications entre services en échec » part si plus d'un quart des appels d'une liaison échouent.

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
