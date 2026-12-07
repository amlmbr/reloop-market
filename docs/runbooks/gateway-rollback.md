# Retour arrière : de NGINX vers la gateway Spring Cloud Gateway

Quand l'utiliser : défaut de la gateway NGINX ou du validateur JWT dont le correctif prendrait plus de temps que la remise en service.
Durée mesurée (le 2026-11-20) : **21 s** vers Spring, **9 s** vers NGINX (preuve : `docs/evidence/migration-nginx-20261120/06-retour-arriere.txt`). Aucune donnée n'est touchée : la gateway est sans état, les volumes `pgdata`, `mongodata`, `kafkadata`, `miniodata` ne sont ni arrêtés ni recréés.

## Pourquoi cela marche
Le service Compose `api-gateway-spring` (profil `rollback`) utilise l'image `reloop-api-gateway:dev` (module Maven `Backend/services/api-gateway`, conservé), publie le **même port hôte** (`GATEWAY_PORT`, 18081) et reprend l'**alias DNS `api-gateway`** (utilisé par `assistant-service`). Les deux gateways ne tournent jamais ensemble : on arrête l'une avant de démarrer l'autre. Les clients (applications, assistant, scripts) ne changent pas.

## Bascule vers la gateway Spring
```powershell
docker compose --profile core stop api-gateway
docker compose --profile core --profile rollback up -d --no-deps api-gateway-spring
```
Vérifier : `docker ps` montre `reloop-market-api-gateway-spring-1 … 127.0.0.1:18081->8080` ; `GET http://localhost:18081/actuator/health/readiness` → 200 ; une requête avec jeton traverse. (Si l'image Spring a disparu : `docker compose --profile core --profile rollback build api-gateway-spring`.)
Supervision : le validateur (`gateway-auth-service`) peut rester démarré (inoffensif). Pour recueillir les métriques Spring, décommenter le job `gateway-spring-rollback` dans `Backend/infrastructure/observability/prometheus/prometheus.yml` puis `docker kill -s HUP reloop-market-prometheus-1`. Les panneaux « gateway NGINX » du tableau Grafana sont alors vides (attendu).
Limites en retour arrière : limitation par `sub` en mémoire (jeton-seau) et jeton validé dans la gateway par Spring, comme avant la migration.

## Retour vers NGINX
```powershell
docker compose --profile core --profile rollback stop api-gateway-spring
docker compose --profile core up -d --no-deps api-gateway
docker compose --profile core --profile rollback rm -f api-gateway-spring
```
Remettre en commentaire le job Prometheus de retour arrière s'il a été décommenté.

## Si NGINX ne démarre pas (avant de basculer)
- `docker compose --profile core build api-gateway` puis `docker run --rm reloop-api-gateway:nginx-1.28.3 nginx -t` : valide la syntaxe (les gabarits sont rendus par l'entrée du conteneur ; `docker logs reloop-market-api-gateway-1` montre l'erreur).
- Les réglages (`RELOOP_RATE_*`, `RELOOP_CORS_ORIGINS`, `RELOOP_MAX_BODY`, `RELOOP_UPSTREAM_READ_TIMEOUT`) se changent dans l'environnement du service puis `docker compose --profile core up -d api-gateway` (recréation en quelques secondes).
