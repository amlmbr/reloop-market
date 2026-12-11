#!/bin/sh
# Démarrage du JobManager (mode application) avec REPRISE : si un point de contrôle COMPLET est retenu dans le volume, le job repart de lui (état des clés et offsets Kafka ensemble) ;
# sinon démarrage À FROID depuis l'instantané batch (ADR-034, amendement). Sans cela, perdre le JobManager ferait REJOUER l'historique de Kafka : Flink réémettrait d'anciennes transitions
# d'alerte (mesuré : 134 incidents et 276 notifications en double) ;  FLINK_RESTORE=false force le démarrage à froid (voir le runbook : à faire en mode shadow).
set -eu
base=/opt/flink/state/checkpoints
latest=""
if [ "${FLINK_RESTORE:-true}" = "true" ] && [ -d "$base" ]; then
  for d in $(ls -dt "$base"/*/chk-* 2>/dev/null); do
    if [ -f "$d/_metadata" ]; then latest="$d"; break; fi          # _metadata est écrit en dernier : un point de contrôle interrompu en est dépourvu
  done
fi
if [ -n "$latest" ]; then
  echo "REPRISE depuis le point de contrôle $latest"
  exec /docker-entrypoint.sh standalone-job --job-classname com.reloop.flink.StockAlertJob --fromSavepoint "file://$latest"
fi
echo "DEMARRAGE A FROID depuis l'instantané batch"
exec /docker-entrypoint.sh standalone-job --job-classname com.reloop.flink.StockAlertJob
