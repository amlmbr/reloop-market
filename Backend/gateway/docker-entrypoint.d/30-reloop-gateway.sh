#!/bin/sh
# Produit, au démarrage, les fragments qui dépendent de l'environnement et ne s'écrivent pas avec envsubst :
#   00-cors-origins.conf : table des origines autorisées (RELOOP_CORS_ORIGINS, séparées par des virgules ; jamais "*")
#   otel-http.inc / otel-server.inc : traces OpenTelemetry (RELOOP_OTEL_ENABLED=true) sinon désactivées
# Les valeurs sont validées avant d'être écrites dans la configuration NGINX (aucune injection de directive).
set -eu
G=/etc/nginx/generated
mkdir -p "$G"

{
  echo '# Origines CORS autorisées (généré au démarrage depuis RELOOP_CORS_ORIGINS)'
  echo 'map $http_origin $cors_origin {'
  echo '    default "";'
  echo "${RELOOP_CORS_ORIGINS:-}" | tr ',' '\n' | while IFS= read -r origin; do
    origin=$(echo "$origin" | tr -d ' ')
    case "$origin" in
      "") continue ;;
      http://*|https://*)
        if echo "$origin" | grep -Eq '^https?://[A-Za-z0-9._:-]+$'; then
          echo "    \"$origin\" \$http_origin;"
        else
          echo "30-reloop-gateway: origine CORS ignorée (caractères non admis) : $origin" >&2
        fi ;;
      *) echo "30-reloop-gateway: origine CORS ignorée (ni http ni https, jamais *) : $origin" >&2 ;;
    esac
  done
  echo '}'
} > "$G/00-cors-origins.conf"

# $reloop_trace_id : identifiant de trace du journal d'accès, renseigné seulement quand les traces sont réellement exportées.
if [ "${RELOOP_OTEL_ENABLED:-false}" = "true" ]; then
  echo 'map $request_id $reloop_trace_id { default $otel_trace_id; }' > "$G/00-trace-id.conf"
  echo "${RELOOP_OTEL_ENDPOINT:-}" | grep -Eq '^[A-Za-z0-9._-]+:[0-9]+$' || { echo "30-reloop-gateway: RELOOP_OTEL_ENDPOINT invalide" >&2; exit 1; }
  cat > "$G/otel-http.inc" <<EOT
otel_exporter {
    endpoint ${RELOOP_OTEL_ENDPOINT};
}
otel_service_name api-gateway;
EOT
  cat > "$G/otel-server.inc" <<'EOT'
otel_trace on;
otel_trace_context propagate;           # lit traceparent/tracestate entrants (W3C) et les transmet aux services, avec le span NGINX comme parent
otel_span_name "$request_method $reloop_route";
EOT
else
  echo 'map $request_id $reloop_trace_id { default ""; }' > "$G/00-trace-id.conf"
  : > "$G/otel-http.inc"
  : > "$G/otel-server.inc"        # sans directive otel : le module exige un bloc otel_exporter dès qu'une directive otel_* est présente
fi
