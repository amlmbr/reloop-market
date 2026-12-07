| Composant | Appel et identité | Attendu | Observé | Verdict |
|---|---|---|---|---|
| Front-office (client) | GET http://localhost:8081/ (navigateur, sans identité) | 200 + application HTML | 200 text/html; charset=utf-8 | conforme |
| Back-office (administration) | GET http://localhost:8082/ (navigateur, sans identité) | 200 + application HTML | 200 text/html; charset=utf-8 | conforme |
| Keycloak (OIDC) | GET /realms/reloop/.well-known/openid-configuration (public) | issuer = http://localhost:18080/realms/reloop | http://localhost:18080/realms/reloop | conforme |
| Keycloak (JWKS) | GET jwks_uri (public) | au moins une clé RS256 de signature | 2 clé(s) ['RS256', 'RSA-OAEP'] | conforme |
| Keycloak (jetons) | login admin.demo / customer.a (PKCE, client public) | access tokens émis | 3 jetons émis (admin, analyste, client) | conforme |
| NGINX (api-gateway) | GET :18081/actuator/health/readiness (public) | 200 UP, Server: nginx | 200 UP Server=nginx | conforme |
| NGINX (version) | docker exec ... nginx -v | nginx/1.28.x | nginx version: nginx/1.28.3 | conforme |
| gateway-auth-service (validateur JWT) | GET :8009/health/ready depuis le conteneur (réseau interne) | UP, clés JWKS chargées | {"status":"UP","jwks":"loaded","jwks_age_seconds":331.3} | conforme |
| Chaîne de contrôle (sans jeton) | GET :18081/v1/orders (sans identité) | 401 Problem UNAUTHENTICATED | 401 UNAUTHENTICATED | conforme |
| Commandes (orders-service) | GET :8001/actuator/health/readiness (direct) puis GET :18081/v1/health/orders (analyste, via NGINX) | 200 UP les deux fois | direct 200 / via gateway 200 UP | conforme |
| Stock (inventory-service) | GET :8002/actuator/health/readiness (direct) puis GET :18081/v1/health/inventory (analyste, via NGINX) | 200 UP les deux fois | direct 200 / via gateway 200 UP | conforme |
| Paiement (payment-service) | GET :8003/actuator/health/readiness (direct) puis GET :18081/v1/health/payment (analyste, via NGINX) | 200 UP les deux fois | direct 200 / via gateway 200 UP | conforme |
| Catalogue (catalog-service) | GET :8004/health/ready (direct) puis GET :18081/v1/health/catalog (analyste, via NGINX) | 200 UP les deux fois | direct 200 / via gateway 200 UP | conforme |
| Indicateurs (insights-service) | GET :8005/health/ready (direct) puis GET :18081/v1/health/insights (analyste, via NGINX) | 200 UP les deux fois | direct 200 / via gateway 200 UP | conforme |
| Réparations (repairs-service) | GET :8006/health/ready (direct) puis GET :18081/v1/health/repairs (analyste, via NGINX) | 200 UP les deux fois | direct 200 / via gateway 200 UP | conforme |
| Assistant (assistant-service) | GET :8007/health/ready (direct) puis GET :18081/v1/health/assistant (analyste, via NGINX) | 200 UP les deux fois | direct 200 / via gateway 200 UP | conforme |
| PostgreSQL | pg_isready (conteneur) ; accès applicatif prouvé par les readiness orders/inventory/payment/insights/repairs/assistant | accepting connections | /var/run/postgresql:5432 - accepting connections | conforme |
| MongoDB (depuis catalog-service, seul propriétaire) | GET catalog-service /health/ready | dépendance mongodb UP | {'mongodb': 'UP'} | conforme |
| Kafka | kafka-topics.sh --list (dans le réseau Docker) | topics reloop.* présents | __consumer_offsets reloop.inventory.events reloop.orders.events reloop.payments.events reloop.repairs.events | conforme |
| Spark + Delta Lake + MinIO (vue pipeline) | GET :18081/v1/dashboard/pipeline (admin, via NGINX) | 200 avec l'état du pipeline | 200 {"available": true, "pipelines": {"process": {"last_batch_id": 1794, "last_event_time": "2026-11-20T | conforme |
| MinIO | GET :19000/minio/health/live | 200 | 200 | conforme |
| Spark (interface du streaming) | GET :14040/ | 200 ou 302 (interface en ligne) | 302 | conforme |
| Prometheus | GET :19090/-/ready | 200 | 200 | conforme |
| Prometheus (cibles dont gateway NGINX, validateur, spanmetrics) | GET /api/v1/targets | toutes les cibles « up » | 15 cibles, hors service : aucune | conforme |
| Métriques NGINX (nginx-prometheus-exporter) | requête nginx_connections_active | une série pour api-gateway | 1 série(s) | conforme |
| Grafana | GET :13000/api/health | 200 database ok | 200 ok | conforme |
| Tempo (stockage et recherche des traces) | GET http://tempo:3200/api/search depuis le réseau Docker (/ready : voir la note) | des traces dont la racine est api-gateway (spans NGINX) | racines ['api-gateway', 'inventory-service', 'orders-service'] ; /ready = wget: server returned error: HTTP/1.1 503 Service Unavailabl | conforme |
| Collecteur OpenTelemetry (spans NGINX → spanmetrics) | requête traces_span_metrics_calls_total{service_name="api-gateway"} | séries issues des spans NGINX | 89 série(s) | conforme |
| Assistant : fournisseur local (Ollama / Llama) | GET :18081/v1/assistant/status (admin, via NGINX) | local READY | mode=auto local=READY modèle=None | conforme |
| Assistant : Azure / Foundry | même appel | NOT_CONFIGURED (jamais déclaré testé) | azure=NOT_CONFIGURED | conforme |
| Ollama | GET :11434/api/tags | modèle llama présent | ['llama3.2:latest', 'qwen2.5:latest', 'mistral:latest'] | conforme |

31/31 lignes conformes.
