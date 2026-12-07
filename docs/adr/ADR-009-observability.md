# ADR-009 — Observabilité : Prometheus, Grafana, OpenTelemetry + Tempo

**Statut** : acceptée — **Volet** : 3 — **Exigences** : DOC-V3-07, DOC-V3-08, DOC-V4-06

## Décision
| Besoin | Outil | Mise en œuvre |
|---|---|---|
| Métriques | **Prometheus 3.15** (collecte toutes les 10 s, rétention 7 j) | services Java : Micrometer (`/actuator/prometheus`, histogrammes HTTP) ; catalogue et insights : `prometheus_client` (`/metrics`) ; relais d'outbox ; Spark (`PrometheusServlet`) ; MinIO ; Keycloak ; **kafka-exporter** |
| Tableaux de bord et alertes | **Grafana 13.2** provisionné par fichiers | « Santé des services », « Flux de données », 5 règles d'alerte (service hors service, retard du pipeline, pipeline bloqué, erreurs 5xx, outbox bloquée) |
| Traces | **OpenTelemetry** (agent Java 2.33.1) → collecteur → **Tempo 2.10** | activé par `OTEL_ENABLED=true` ; une requête gateway → orders → inventory → payment est **une seule trace** |
| Logs | JSON structurés sur la sortie standard, `correlation_id` propagé et renvoyé dans chaque erreur | pas d'agrégateur de logs (non retenu) |

Le **retard Kafka** n'existe pas côté consommateur (Spark ne valide pas ses offsets dans un groupe Kafka) : le pipeline enregistre les offsets ingérés dans `analytics.ingest_offsets`,
insights-service les expose en métrique, et Prometheus calcule `offset de fin Kafka − offset ingéré`.

## Conséquences
- Les métriques `/actuator/prometheus` et `/metrics` ne portent aucune donnée personnelle ni secret ; elles ne sont **pas routées par la gateway**, mais restent joignables sur les ports locaux (127.0.0.1) : à isoler (port de gestion séparé, réseau dédié) en production.
- Le catalogue (Python) n'est **pas instrumenté en traces** ; la trace s'arrête donc aux services Java.
- Les alertes Grafana n'ont **aucun canal de notification** (état visible dans l'interface seulement) : pas d'e-mail ni de webhook configuré.
- Pas de collecte des métriques de ressources des conteneurs (cAdvisor non retenu).
