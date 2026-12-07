# API Gateway ReLoop : NGINX Open Source 1.28.3 (Alpine) AVEC le module officiel ngx_otel_module (traces OpenTelemetry).
# Vérification de l'image : `docker run --rm reloop-api-gateway:nginx nginx -V` (http_auth_request_module, stub_status, realip, ssl).
# NB : ngx_http_auth_jwt_module (validation JWT native) est réservé à NGINX Plus : le jeton est validé par gateway-auth-service
# via auth_request (module Open Source). Aucune dépendance à une offre commerciale.
FROM nginx:1.28.3-alpine-otel

COPY nginx.conf /etc/nginx/nginx.conf
COPY routes.conf /etc/nginx/reloop/routes.conf
COPY deprecations.conf /etc/nginx/reloop/deprecations.conf
COPY snippets/ /etc/nginx/snippets/
COPY templates/ /etc/nginx/templates/
COPY docker-entrypoint.d/30-reloop-gateway.sh /docker-entrypoint.d/30-reloop-gateway.sh

# Réglages par défaut (surchargés par compose / .env). Débit : 20 appels/s et rafale de 60 par utilisateur (comme l'ancienne gateway Spring).
ENV NGINX_ENVSUBST_OUTPUT_DIR=/etc/nginx/generated \
    NGINX_ENVSUBST_FILTER=^RELOOP_ \
    RELOOP_RATE_REFILL=20 \
    RELOOP_RATE_CAPACITY=60 \
    RELOOP_RATE_IP=300 \
    RELOOP_RATE_IP_BURST=600 \
    RELOOP_RATE_LOGIN=10 \
    RELOOP_RATE_LOGIN_BURST=30 \
    RELOOP_CONN_IP=500 \
    RELOOP_MAX_BODY=1m \
    RELOOP_UPSTREAM_READ_TIMEOUT=10s \
    RELOOP_CORS_ORIGINS=http://localhost:8081,http://localhost:8082 \
    RELOOP_OTEL_ENABLED=false \
    RELOOP_OTEL_ENDPOINT=otel-collector:4317 \
    RELOOP_DNS_RESOLVER=127.0.0.11 \
    RELOOP_AUTH_UPSTREAM=gateway-auth-service:8009

# Exécution sans privilège : l'utilisateur nginx écrit seulement dans /tmp et dans le dossier des fichiers générés.
RUN chmod +x /docker-entrypoint.d/30-reloop-gateway.sh \
 && mkdir -p /etc/nginx/generated /usr/share/nginx/empty \
 && chown -R nginx:nginx /etc/nginx/generated /var/cache/nginx
USER nginx
EXPOSE 8080
HEALTHCHECK --interval=10s --timeout=3s --retries=10 --start-period=5s CMD wget -qO- http://127.0.0.1:8080/actuator/health/readiness | grep -q '"status":"UP"'
