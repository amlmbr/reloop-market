# api-gateway : NGINX Open Source + validateur JWT interne

> **État : implémenté et vérifié le 2026-11-20** (voir [le rapport de recette](../evidence/migration-nginx-20261120/RAPPORT.md)). Décision : [ADR-013](../adr/ADR-013-migration-gateway-nginx.md), qui remplace la partie « produit » de [ADR-005](../adr/ADR-005-gateway-and-toolchain.md).
> **Produit** : NGINX **1.28.3** (image `nginx:1.28.3-alpine-otel`, modules `http_auth_request`, `http_stub_status`, `ngx_otel_module`) + `gateway-auth-service` (FastAPI, PyJWT). **Rien de commercial** : le module `ngx_http_auth_jwt_module` (NGINX Plus) n'est pas utilisé.
> **Code** : `Backend/gateway/` (configuration NGINX, image) et `Backend/services/gateway-auth-service/` (validateur). **Port hôte** : `GATEWAY_PORT` (défaut **18081**, inchangé : aucun client à modifier). L'ancienne gateway Spring est conservée pour le retour arrière : [runbook](../runbooks/gateway-rollback.md).
> Table des routes et des fonctions avant/après : [gateway-avant-apres.md](gateway-avant-apres.md).

## Rôle
Point d'entrée public unique des API `http://localhost:18081` → services (réseau Compose). Il **route**, **fait contrôler l'identité** (jeton Bearer) et **limite les appels**. Il n'**autorise** pas à la place des services : chaque service revalide le jeton et applique ses droits (défense en profondeur ; testé : `customer` reçoit 403 de l'inventaire via la gateway).

| Responsabilité | Qui |
|---|---|
| Connexion, comptes, rôles, émission des jetons | **Keycloak** (OIDC, PKCE). Servi sur son propre port (`http://localhost:18080`, sans préfixe) : aucun flux de connexion ne traverse la gateway ; issuer = `http://localhost:18080/realms/reloop`, inchangé |
| « Ce jeton est-il authentique, non expiré, du bon émetteur et de la bonne audience ? » | **gateway-auth-service**, appelé par NGINX (`auth_request`) |
| « Cet utilisateur peut-il faire cette action sur cet objet ? » | **services métier** (rôles par route, contrôle d'objet, permissions GraphQL) |

## Chaîne de traitement d'une requête `/v1/**`
```
client ──► NGINX :8080
           1. rewrite    : pré-vérification CORS (OPTIONS) répondue sans jeton ; identifiant de corrélation validé ou généré
           2. preaccess  : limit_conn par adresse (garde-fou)
           3. access     : auth_request /_auth ──► gateway-auth-service GET /validate   (Authorization transmis, corps supprimé)
                             204 → identité vérifiée (sub, rôles, client) ; 401 → refus ; autre/aucune réponse → 503 (échec fermé)
           4. try_files  : redirection interne vers @routed (là, l'identité vérifiée existe)
           5. @routed    : limit_req par identité (reloop_user) et par adresse (reloop_ip) → 429 si dépassé
                           route d'après routes.conf, en-têtes d'identité forgés retirés, proxy_pass vers le service (résolution DNS Docker à chaque requête)
```
Pourquoi cette redirection interne : `limit_req` s'exécute en phase *preaccess*, **avant** `auth_request` (phase *access*). Dans la location qui porte `auth_request`, la clé `$auth_sub` est encore vide et rien n'est limité. De plus `limit_req` ne s'évalue qu'**une fois** par requête (vérifié à l'essai : [02-experience-limit-req-phase.md](../evidence/migration-nginx-20261120/02-experience-limit-req-phase.md)) : toutes les zones `limit_req` sont donc dans `@routed`, et seule une limite de **connexions** (`limit_conn`) protège l'entrée avant l'authentification.

## Routes (`Backend/gateway/routes.conf`)
| Chemin public | Service | Chemin interne |
|---|---|---|
| `/v1/catalog/**` (GraphQL : `POST /v1/catalog/graphql`) | catalog-service `:8004` | identique (aucune réécriture) |
| `/v1/orders`, `/v1/orders/**`, `/v1/customers/**`, `/v1/diagnostics` | orders-service `:8001` | identique |
| `/v1/warehouses/**`, `/v1/inventory/**`, `/v1/availability` | stock-service `:8002` | identique |
| `/v1/payments/**` | payment-service `:8003` | identique |
| `/v1/dashboard/**`, `/v1/alerts` | insights-service `:8005` | identique |
| `/v1/repairs`, `/v1/repairs/**`, `/v1/recommendations` | repairs-service `:8006` | identique |
| `/v1/assistant/**` | assistant-service `:8007` | identique |
| `/v1/health/{orders,inventory,payment}` | services Java | `/actuator/health/readiness` |
| `/v1/health/{catalog,insights,repairs,assistant}` | services Python | `/health/ready` |
| `/actuator/health`, `/actuator/health/{liveness,readiness}` | NGINX lui-même (la readiness interroge le validateur) | — |
| tout le reste | 404 Problem (rien d'exposé : ni `actuator/env`, ni table de routage, ni `/metrics`) | — |

- **Une seule table** : `routes.conf` (trois `map` : chemin → route, route → destination, route → réécriture). Les chemins sont décidés sur `$uri` (normalisé par NGINX) ; une montée d'arborescence (`/v1/orders/..%2f..%2factuator/prometheus`) donne 404, testé.
- **Barre oblique** : `proxy_pass http://$reloop_target;` (variable, **sans** partie URI) transmet l'URI d'origine telle quelle ; aucun chemin n'est amputé ni dupliqué. `/v1/orders` et `/v1/orders/` atteignent `orders-service` et reçoivent la même réponse qu'en appel direct ; `/v1/ordersX` donne 404 (même sémantique que `Path=/v1/orders/**`).
- **Résolution** : les cibles sont des variables, donc résolues à l'exécution par `resolver 127.0.0.11 valid=5s`. Si un service est recréé avec une autre adresse, NGINX la retrouve sans rechargement (test : adresse changée volontairement, route de nouveau servie en moins de 20 s). Contrepartie assumée : pas de pool de connexions persistantes vers l'amont (pas de bloc `upstream`, qui figerait l'adresse au démarrage).

```mermaid
sequenceDiagram
    participant C as Client (app web, assistant, script)
    participant N as NGINX api-gateway :8080
    participant V as gateway-auth-service :8009
    participant S as Service métier (Spring ou FastAPI)
    participant K as Keycloak :8080 (réseau interne)
    C->>N: requête /v1/... + Authorization: Bearer
    N->>V: GET /validate (sans corps métier)
    V-->>K: JWKS (cache 300 s, rechargement borné)
    alt jeton accepté
        V-->>N: 204 + X-Auth-Sub / Roles
        N->>N: redirection interne, limit_req (clé = sub)
        N->>S: requête + Authorization + X-Correlation-Id (en-têtes forgés retirés)
        S->>S: revalide le jeton, applique rôles et droits sur l'objet
        S-->>N: réponse (2xx, 403, 404...)
        N-->>C: réponse + X-Correlation-Id
    else jeton refusé
        V-->>N: 401 + WWW-Authenticate
        N-->>C: 401 Problem UNAUTHENTICATED
    else validateur indisponible
        N-->>C: 503 Problem AUTH_UNAVAILABLE
    end
```

## Contrôle d'identité (gateway-auth-service)
- `GET /validate` reçoit l'en-tête `Authorization`, `X-Original-Method`, `X-Original-URI` (sans chaîne de requête dans les journaux) et `X-Correlation-Id`. Il ne reçoit **pas** le corps de la requête métier (`proxy_pass_request_body off`).
- Vérifie : **algorithme** (RS256 seul ; `none` et HS* refusés à la construction), **signature** (clés JWKS Keycloak), **expiration** et **nbf** (tolérance 5 s), **issuer**, **audience** `reloop-api`, présence de `sub`/`exp`/`iss`/`aud`, **type** Bearer (un ID token est refusé).
- **JWKS** : cache de 300 s ; un `kid` inconnu déclenche **un** rechargement, au plus un toutes les 10 s (une rafale de jetons à `kid` aléatoires ne se transforme pas en rafale vers Keycloak) ; si Keycloak est injoignable, les clés encore valides continuent de servir, puis **échec fermé** (503, jamais « accepté »). Rotation testée (tests unitaires).
- Réponses : `204` + `X-Auth-Sub`, `X-Auth-Roles`, `X-Auth-Client` ; `401` + `WWW-Authenticate: Bearer realm="reloop"` (aucun jeton) ou `Bearer realm="reloop", error="invalid_token", error_description="<motif>"` (motifs : `expired`, `not_yet_valid`, `signature`, `issuer`, `audience`, `claims`, `token_type`, `algorithm`, `malformed`, `unknown_key`) ; `503` si les clés sont inaccessibles. NGINX recopie `WWW-Authenticate` (une seule occurrence, testé) et fabrique le corps Problem.
- **Validateur indisponible** (arrêté, gelé, erreur) ⇒ NGINX répond `503 AUTH_UNAVAILABLE` avec `Retry-After: 2` sur **toute** route protégée : aucun accès « par défaut ». La pré-vérification CORS reste servie (elle n'a pas de jeton), `/actuator/health/readiness` passe à `DOWN`.
- Les valeurs `X-Auth-*` ne servent qu'aux journaux et à la clé de limitation ; elles sont **supprimées** de tout appel entrant (`proxy_set_header X-Auth-Sub ""` …) et jamais transmises aux services. Les services ne lisent l'identité que dans le jeton Bearer (inchangé).
- **Pourquoi Python** : même langage et mêmes bibliothèques (PyJWT, FastAPI, prometheus-client) que `catalog-service` dont il reprend la validation ; image de 156 Mo (contre 388 Mo pour l'ancienne gateway Java), durée moyenne de validation mesurée **0,84 ms** (674 décisions, histogramme `gwauth_validation_duration_seconds`). Un module Java Spring aurait réutilisé `reloop-common`, mais coûté un second démarrage de JVM sur le chemin critique de chaque appel.

## Limitation d'appels
| Zone | Clé | Réglage par défaut | Dépassement |
|---|---|---|---|
| `reloop_user` (`limit_req`) | **claim `sub` du jeton vérifié** (`auth_request_set`) | `20 r/s`, rafale `60` sans délai (`RELOOP_RATE_REFILL`, `RELOOP_RATE_CAPACITY`) — **mêmes valeurs que l'ancien jeton-seau Spring** | `429 RATE_LIMITED` + `Retry-After: 1` |
| `reloop_ip` (`limit_req`) | adresse TCP du client (`$binary_remote_addr`) — **jamais** `X-Forwarded-For` | `300 r/s`, rafale `600` (`RELOOP_RATE_IP`, `RELOOP_RATE_IP_BURST`) : filet de sécurité large, car derrière Docker Desktop tous les navigateurs locaux partagent une même adresse | `429` |
| `reloop_conn` (`limit_conn`) | adresse TCP | `500` connexions simultanées (`RELOOP_CONN_IP`), en amont de l'authentification | `429` |

Mesure : 400 appels en rafale d'un même utilisateur → 99 acceptés / 301 refusés en 2,2 s (≈ 60 de rafale + 20/s) ; un autre utilisateur de la même adresse n'est pas limité ; une fausse adresse `X-Forwarded-For` différente à chaque appel n'évite pas la limite (testé). **Recette** : les mêmes variables permettent d'abaisser les seuils (`RELOOP_RATE_CAPACITY=5 docker compose up -d api-gateway`) sans toucher au code ; la configuration normale reste celle du tableau. Usage ordinaire de l'interface (6 appels/s pendant 8 s) : aucun 429 (testé).
**Limite assumée** : compteurs en mémoire partagée *de l'instance* NGINX ; avec plusieurs instances la limite serait multipliée (comme l'ancienne gateway) ; pas de stockage partagé.

## HTTP, CORS, tailles, délais, reprises
- **CORS** : origines explicites `RELOOP_CORS_ORIGINS` (défaut `http://localhost:8081,http://localhost:8082`, jamais `*`, sans cookies). Pré-vérification `OPTIONS` répondue **200 sans jeton** pour une origine déclarée, **403 Problem** sinon ; en-têtes exposés `X-Correlation-Id`, `Retry-After`, `Idempotent-Replay` ; posés aussi sur les erreurs.
- **Corrélation** : `X-Correlation-Id` fourni par le client conservé s'il est sûr (`[A-Za-z0-9._-]{1,64}`), sinon généré (32 hexadécimaux) ; transmis aux services, renvoyé **une seule fois**, repris dans le corps `correlation_id` des erreurs.
- **En-têtes de confiance** : `X-Forwarded-For` = adresse réelle du pair (écrase la valeur du client), `X-Forwarded-Proto`, `X-Forwarded-Host`. **Supprimés** s'ils viennent du client : `X-User`, `X-Roles`, `X-User-Id`, `X-On-Behalf-Of`, `X-Simulate`, `X-Simulate-Payment`, `X-Auth-*`.
- **Taille** : `client_max_body_size 1m` → `413 PAYLOAD_TOO_LARGE` (Problem). Délais : connexion 2 s, envoi 10 s, lecture 10 s (`RELOOP_UPSTREAM_READ_TIMEOUT`), en-têtes/corps client 10 s. Service arrêté → `503 UPSTREAM_UNAVAILABLE` ; gelé → `504 UPSTREAM_TIMEOUT` (testé, avec `stop` et `pause`).
- **Aucune reprise automatique** (`proxy_next_upstream off`) : une écriture n'est jamais rejouée par le proxy. Le rejeu est la décision du client, protégé par la clé d'idempotence de `orders-service` (testé : rejeu avec la même clé → même commande, `Idempotent-Replay: true`).
- **Streaming** : le chat de l'assistant n'utilise ni SSE ni WebSocket (`POST /v1/assistant/chat` → `202` + sondage de `GET /v1/assistant/tasks/{id}`) ; la mise en mémoire tampon par défaut convient et **aucune mise à niveau WebSocket n'est configurée** : si un transport progressif était ajouté, il faudrait `proxy_buffering off` et `Upgrade`/`Connection` sur la route concernée.
- **TLS** : développement local en HTTP, y compris vers l'amont (réseau Compose). Aucune connexion HTTPS sortante n'existe dans la gateway ; `proxy_ssl_verify` serait à poser avec la chaîne de confiance appropriée le jour où un amont HTTPS serait ajouté.

## Observabilité de la gateway
- **Journal d'accès JSON** (stdout) : `ts`, `correlation_id`, `request_id`, `trace_id`, `method`, `path` (sans chaîne de requête), `route`, `status`, `duration_s`, `upstream`, `upstream_status`, `upstream_s`, `sub`, `roles`, `client`, `remote_addr`. **Jamais** d'en-tête `Authorization`, de jeton ni de corps (testé).
- **Événements de sécurité** : refus d'identité dans le journal du validateur (`event: auth.rejected`, `reason`, `method`, `path`, `correlation_id`) ; refus de droit (403) dans le journal d'audit du service métier (`reloop.audit`, identité + rôles + action) ; la ligne d'accès NGINX relie les deux par `correlation_id`.
- **Métriques Prometheus** : `nginx-prometheus-exporter` lit `stub_status` (`:8088`, non publié) → `nginx_connections_active`, `nginx_http_requests_total` ; le validateur expose `gwauth_decisions_total{outcome,reason}`, `gwauth_validation_duration_seconds`, `gwauth_jwks_refresh_total`, `gwauth_jwks_age_seconds` ; le collecteur OpenTelemetry dérive **durée et statut par route** des spans NGINX (`traces_span_metrics_*{service_name="api-gateway"}`, connecteur `spanmetrics`). Tableau Grafana « Santé des services » : panneaux gateway.
- **Traces** (avec `OTEL_ENABLED=true`) : `ngx_otel_module` émet un span par requête (nom `<MÉTHODE> <route>`), lit et transmet `traceparent`/`tracestate` (W3C) aux services Java instrumentés. **Le validateur n'émet aucun span** (journaux et métriques seulement) : la sous-requête d'authentification n'apparaît pas comme un span distinct. Un identifiant dans un journal et une trace distribuée sont deux preuves distinctes.

## Limites connues
- Une seule instance NGINX et un seul validateur : pas de haute disponibilité (le validateur indisponible = accès refusé, par conception).
- Pas de pool de connexions vers l'amont (conséquence de la résolution dynamique) : +~4 ms par appel mesuré (voir ci-dessous).
- Pas de TLS (développement), pas de WebSocket/SSE (inutiles ici), limitation non distribuée.
- Pas de rechargement à chaud des routes : modifier `routes.conf` exige de reconstruire l'image (`docker compose up -d --build api-gateway`).

## Coût mesuré (poste de développement, 300 appels séquentiels, jeton valide)
| Chemin | p50 | p95 | p99 |
|---|---|---|---|
| direct `orders-service :8001` | 9,0 ms | 13,5 ms | 16,1 ms |
| **NGINX + validateur** `:18081` | **12,8 ms** | 18,7 ms | 24,3 ms |
| ancienne gateway Spring (retour arrière) | 26,1 ms | 35,8 ms | 44,4 ms |
Surcoût de la chaîne NGINX + validation : **≈ +3,7 ms** (p50) ; la gateway précédente ajoutait ≈ +17 ms. Preuves : `05-latence-nginx.json`, `05b-latence-spring-retour-arriere.json`. Mesure locale, pas un benchmark.

## Qui fait quoi (gateway et services)
| Contrôle | Gateway (NGINX + validateur) | Services métier |
|---|---|---|
| Validation du jeton (signature RS256, `iss`, `aud`, expiration, type Bearer) | oui — `gateway-auth-service`, clés lues par JWKS | **oui, de nouveau** (`reloop-common` `SecurityConfig` / `TokenValidator`) |
| Droit par route | non | oui — `sec/RouteRules` puis `@PreAuthorize` ; GraphQL : permission par requête et mutation |
| Contrôle d'objet (un client ne voit que ses commandes ou dossiers) | non | oui |
| Limitation d'appels | oui — `limit_req` par `sub` et par adresse, `limit_conn` | non |
| Délais amont, CORS, en-têtes d'identité forgés retirés, corrélation | oui | non |
| Idempotence, Saga, invariants SQL | non | oui |
| Journal des refus | 401 : validateur ; ligne d'accès NGINX | 403 : journal d'audit du service (identité, rôles, action ; jamais le jeton) |
