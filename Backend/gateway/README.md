# gateway — API Gateway NGINX Open Source

Entrée publique unique des API (`http://localhost:18081`). Documentation complète : [docs/architecture/gateway.md](../../docs/architecture/gateway.md) ; décision : [ADR-013](../../docs/adr/ADR-013-migration-gateway-nginx.md).

| Fichier | Rôle |
|---|---|
| `Dockerfile` | `nginx:1.28.3-alpine-otel` épinglé ; copie la configuration ; exécution en utilisateur `nginx` ; healthcheck sur `/actuator/health/readiness` |
| `nginx.conf` | contexte global, chemins temporaires hors privilège, `include` des fichiers générés |
| `routes.conf` | **table de routage** : chemin → route → service:port ; réécriture des sondes de santé |
| `deprecations.conf` | routes dépréciées : en-têtes `Deprecation`, `Sunset`, `Link` |
| `templates/10-http.conf.template` | journal JSON, corrélation, CORS, zones `limit_req` / `limit_conn` (variables `RELOOP_*` substituées au démarrage) |
| `templates/20-server.conf.template` | serveur public `:8080` (chaîne d'authentification, `@routed`, erreurs Problem) et serveur `:8088` (stub_status interne) |
| `templates/proxy.inc.template` | politique d'appel des services : en-têtes de confiance, délais, aucune reprise |
| `snippets/` | `auth-gate.conf` (auth_request), `cors-preflight.conf`, `response-headers.conf` |
| `docker-entrypoint.d/30-reloop-gateway.sh` | génère la table des origines CORS (validées) et la configuration OpenTelemetry |

## Vue d'ensemble
| | |
|---|---|
| **Technologie** | NGINX 1.28 Open Source + module OpenTelemetry · `gateway-auth-service` |
| **Port** | 18081 (entrée publique unique des API) |
| **Rôle** | routage vers les services, **limitation d'appels** (par utilisateur et par adresse IP), CORS, vérification du jeton avant toute transmission |

### Pourquoi NGINX
Une passerelle **légère, rapide et sans état** suffit : la décision d'accès est déléguée à `gateway-auth-service` (`auth_request`), la table de routage tient dans `routes.conf` (vérifiée par un test contre l'OpenAPI : toute route du contrat doit être routée vers le bon service). Les routes de la plateforme : `/v1/orders`, `/v1/catalog`, `/v1/repairs`, **`/v1/repairers`**, `/v1/assistant`, `/v1/reports`, `/v1/alerts`, etc.

## Réglages (variables d'environnement du service `api-gateway`)
| Variable | Défaut | Effet |
|---|---|---|
| `RELOOP_RATE_REFILL` / `RELOOP_RATE_CAPACITY` | `20` / `60` | appels par seconde et rafale **par utilisateur** (claim `sub`) |
| `RELOOP_RATE_IP` / `RELOOP_RATE_IP_BURST` / `RELOOP_CONN_IP` | `300` / `600` / `500` | filets par adresse TCP |
| `RELOOP_RATE_LOGIN` / `RELOOP_RATE_LOGIN_BURST` | `10` / `30` | routes publiques de connexion `/v1/auth/*`, **par adresse** |
| `RELOOP_CORS_ORIGINS` | `http://localhost:8081,http://localhost:8082` | origines autorisées (jamais `*`) |
| `RELOOP_MAX_BODY` | `1m` | taille maximale d'un corps (413 au-delà) ; exception : l'envoi d'une photographie de produit accepte 6 Mo, sur son seul chemin (ADR-038) |
| `RELOOP_UPSTREAM_READ_TIMEOUT` | `10s` | délai de lecture des services |
| `OTEL_ENABLED` (→ `RELOOP_OTEL_ENABLED`) | `false` | traces `ngx_otel_module` vers `otel-collector:4317` |
Recette de la limitation : `RELOOP_RATE_CAPACITY=5 RELOOP_RATE_REFILL=2 docker compose --profile core up -d api-gateway` (abaisse les seuils sans toucher au code), puis revenir aux valeurs par défaut.

## Commandes
```powershell
docker compose --profile core build api-gateway gateway-auth-service
docker compose --profile core up -d gateway-auth-service api-gateway
docker run --rm reloop-api-gateway:nginx-1.28.3 nginx -V      # version et modules compilés
docker exec reloop-market-api-gateway-1 nginx -t               # valide la configuration rendue
docker exec reloop-market-api-gateway-1 nginx -T               # affiche la configuration effective
docker logs --since 5m reloop-market-api-gateway-1             # journal d'accès JSON
.venv/Scripts/python -m pytest tests/contract/test_gateway_config.py -q          # routes vs contrat OpenAPI, règles de sécurité
.venv/Scripts/python -m pytest tests/integration/services/test_gateway.py tests/integration/services/test_nginx_gateway.py -q
```
**Piège connu** : `limit_req` ne s'évalue qu'une fois par requête et avant `auth_request` : ne jamais en poser dans la location `/v1/` (voir gateway.md) ; le test de contrat le vérifie.

## Routes ajoutées le 2026-12-18
- **Catalogue public sans connexion** (GET/HEAD/OPTIONS seulement, limite par adresse IP) : `/v1/catalog/public/products`, `/v1/catalog/public/products/{id}`, `/v1/catalog/public/referentials` (ADR-041). Tout le reste de `/v1/catalog` exige un jeton.
- `/v1/reports/monthly-revenue` → insights-service (`routes.conf`).
- Répartition entre plusieurs instances d'un service : le nom du service est résolu toutes les 5 s (`resolver … valid=5s`) ; voir `docs/scalabilite.md`.
