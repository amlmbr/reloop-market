# Migration de la gateway : table avant / après

Avant : Spring Cloud Gateway Server WebMVC 5.0.2 (Spring Boot 4.1.2, Java 21), module `Backend/services/api-gateway` — **conservé** pour le retour arrière ([runbook](../runbooks/gateway-rollback.md)).
Après : NGINX 1.28.3 Open Source (`Backend/gateway/`) + `gateway-auth-service` (`Backend/services/gateway-auth-service/`). Décision : [ADR-013](../adr/ADR-013-migration-gateway-nginx.md). Fonctionnement : [gateway.md](gateway.md).
Les numéros de ligne « avant » sont ceux du code **avant** migration (inchangé dans le dépôt) ; les preuves sont dans [le rapport de recette](../evidence/migration-nginx-20261120/RAPPORT.md).

## 1. Routes publiques (aucun contrat client modifié)
| Chemin public | Méthodes | Service et port (réseau Docker) | Avant : `application.yml` | Après : `routes.conf` | Réécriture | Test |
|---|---|---|---|---|---|---|
| `/v1/catalog/**` (`POST /v1/catalog/graphql`) | POST (GraphQL), GET | `catalog-service:8004` | l. 16-19 `Path=/v1/catalog/**` | `~^/v1/catalog(/\|$)` → `catalog` | aucune | `test_every_public_route_reaches_its_service` |
| `/v1/orders`, `/v1/orders/**`, `/v1/customers/**`, `/v1/diagnostics` | GET, POST… | `orders-service:8001` | l. 20-23 | `~^/v1/(orders\|customers)(/\|$)`, `/v1/diagnostics` → `orders` | aucune | idem + `test_path_boundaries_…` |
| `/v1/warehouses/**`, `/v1/inventory/**`, `/v1/availability` | GET, POST | `stock-service:8002` | l. 24-27 | `~^/v1/(warehouses\|inventory)(/\|$)`, `/v1/availability` → `inventory` | aucune | idem |
| `/v1/payments/**` | GET, POST | `payment-service:8003` | l. 28-31 | `~^/v1/payments(/\|$)` → `payment` | aucune | idem |
| `/v1/dashboard/**`, `/v1/alerts` | GET | `insights-service:8005` | l. 32-35 | `~^/v1/dashboard(/\|$)`, `/v1/alerts` → `insights` | aucune | idem |
| `/v1/repairs`, `/v1/repairs/**`, `/v1/recommendations` | GET, POST | `repairs-service:8006` | l. 36-39 | `~^/v1/repairs(/\|$)`, `/v1/recommendations` → `repairs` | aucune | idem |
| `/v1/assistant/**` (chat, tâches, conversations, brouillons, statut) | GET, POST, PATCH, DELETE | `assistant-service:8007` | l. 40-43 | `~^/v1/assistant(/\|$)` → `assistant` | aucune | idem |
| `/v1/health/{orders,inventory,payment}` | GET | services Java | l. 44-61 `SetPath=/actuator/health/readiness` | `reloop_rewrite` | `/actuator/health/readiness` | `test_health_routes_rewrite_…` |
| `/v1/health/{catalog,assistant,repairs,insights}` | GET | services Python | l. 62-79 `SetPath=/health/ready` | `reloop_rewrite` | `/health/ready` | idem |
| `/actuator/health`, `/actuator/health/{liveness,readiness}` | GET | **la gateway elle-même** | `SecurityConfig` l. 43 (`permitAll`) | `location` dédiées (la readiness interroge le validateur) | — | `test_gateway_is_ready_…` |
| `/actuator/prometheus`, `/actuator/info` | GET | gateway (métriques Spring) | `SecurityConfig` l. 43-45 (publics) | **supprimés** : métriques par exporteur et par spans | — | `test_internal_endpoints_are_not_reachable_…` |
| autre chemin `/v1/**` authentifié | tous | — | 404 Problem (Spring) | 404 `NOT_FOUND` après authentification | — | `test_unrouted_path_is_a_clean_404` |
| autre chemin hors `/v1/**` | tous | — | 401/403/404 | 404 Problem sans authentification | — | idem |

Ports publics inchangés : `127.0.0.1:${GATEWAY_PORT:-18081}` → conteneur `:8080`. Nom DNS interne `api-gateway:8080` conservé (utilisé par `assistant-service` : `ASSISTANT_GATEWAY_URL=http://api-gateway:8080`). Keycloak reste sur `http://localhost:18080` (sans préfixe, hors gateway), issuer inchangé.

## 2. Fonctions : équivalent NGINX de chacune
| Fonction | Avant (fichier, lignes) | Après (NGINX / validateur) | Écart ou précision |
|---|---|---|---|
| Routage | `application.yml` l. 15-80 (`Path=`) | `Backend/gateway/routes.conf` (3 `map`) + `proxy_pass http://$reloop_target;` | table unique, vérifiée contre tous les chemins du contrat OpenAPI (`tests/contract/test_gateway_config.py`) |
| Chemins internes / réécritures | `SetPath=` (7 routes de santé) | `rewrite ^ $reloop_rewrite break;` | identiques |
| Noms DNS, ports | variables `RELOOP_*_URL` (hôte local par défaut) | noms Compose fixes dans `routes.conf` | non réglables par variable : modifier le fichier |
| Validation JWT : signature, algorithme, `iss`, `aud`, `exp`, type | `reloop-common` `SecurityConfig` l. 60-80 (`NimbusJwtDecoder`, RS256) | `gateway-auth-service` `security/tokens.py` (PyJWT, JWKS) via `auth_request` | mêmes contrôles ; **ajouts** : `nbf` explicite, motif de refus, rechargement JWKS borné |
| Refus 401 | `ProblemAuthHandlers` (Problem `UNAUTHENTICATED`) | `@err_unauthenticated` (même corps) + `WWW-Authenticate` du validateur | `WWW-Authenticate` : motif `invalid_token` désormais présent |
| Rôles, droits par route, contrôle d'objet | services (`RouteRules`, `@PreAuthorize`, services) | **inchangé : services** | la gateway ne décidait pas des rôles avant, ne le fait pas après |
| Comptes techniques (`service_account`) | rôle lu par les services | **inchangé** ; le jeton Client Credentials traverse (validé comme les autres) | les services Java les appellent en direct, sans gateway |
| En-têtes d'identité forgés | `HeaderSanitizerFilter` | `proxy_set_header X-User "" …` (`proxy.inc.template`) | + `X-Auth-*` (nouveaux) |
| CORS et OPTIONS | `CorsConfig` | `cors-preflight.conf`, `response-headers.conf`, table `$cors_origin` | OPTIONS : 200 (origine déclarée) / 403 sinon (identique) |
| Limitation d'appels | `RateLimitFilter` : jeton-seau par `sub`, 60 + 20/s | `limit_req zone=reloop_user` (clé `$auth_sub`), `20r/s`, rafale `60` ; + `reloop_ip`, `limit_conn` | **phase** : voir [gateway.md](gateway.md) ; `Retry-After` fixe à 1 s (Spring : calculé) |
| Timeouts | `UpstreamHttpConfig` : connexion 2 s, lecture 10 s | `proxy_connect_timeout 2s`, `proxy_read_timeout 10s` | identiques ; erreurs : 503 `UPSTREAM_UNAVAILABLE`, 504 `UPSTREAM_TIMEOUT` |
| Reprises | aucune | `proxy_next_upstream off` | explicite |
| Taille maximale | défauts Tomcat | `client_max_body_size 1m` → 413 | **nouveau** (explicite) |
| Streaming, WebSocket | non utilisés | non configurés (documenté) | le chat est asynchrone : `202` + sondage |
| Logs | JSON ECS (Spring) | JSON d'accès NGINX (`log_format reloop`) + journal du validateur | champs différents, mêmes informations clés |
| Métriques | Micrometer `/actuator/prometheus` | `nginx-prometheus-exporter` + `gwauth_*` + `spanmetrics` | latence par route : **seulement avec `OTEL_ENABLED=true`** |
| Propagation de trace | agent OpenTelemetry Java | `ngx_otel_module` (`otel_trace_context propagate`) | le validateur n'émet pas de span |
| Corrélation | `CorrelationFilter` (`reloop-common`) | `$reloop_cid` (validé, sinon généré) | valeur ajoutée : identifiant rejeté s'il contient des caractères dangereux |
| Healthcheck | `/actuator/health/readiness` (bash `/dev/tcp`) | `wget` sur `/actuator/health/readiness` (dépend du validateur) | — |
| Routes Keycloak, interfaces, outils d'exploitation | **aucune** (Keycloak :18080, apps :8081/:8082, Grafana :13000, Prometheus :19090 sont publiés directement) | idem | volontaire : un seul point d'entrée pour les **API** |

## 3. Clients et URL vérifiés
| Client | URL utilisée | Impact |
|---|---|---|
| front-office, back-office | `EXPO_PUBLIC_API_URL` (défaut `http://localhost:18081`, `Frontend/apps/*/src/config.ts`) | aucun |
| assistant-service → API | `ASSISTANT_GATEWAY_URL=http://api-gateway:8080` (jeton de l'utilisateur) | aucun : alias conservé, y compris en retour arrière |
| scripts et tests | `GATEWAY_PORT` (défaut 18081) : `scripts/acceptance_lib.py`, `demo_*.py`, `tests/integration/**` | aucun |
| services Java entre eux (Saga) | `http://stock-service:8002`, `http://payment-service:8003` (directs) | aucun : jamais via la gateway |
| `repairs-service` → catalogue, stock | `http://catalog-service:8004/...`, `http://stock-service:8002` (directs) | aucun |
