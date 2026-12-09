#!/bin/sh
# Initialisation idempotente de MinIO : 4 zones + utilisateur de pipeline à droits limités à ces zones.
set -eu
mc alias set local http://minio:9000 "$MINIO_ROOT_USER" "$MINIO_ROOT_PASSWORD" > /dev/null
for zone in raw staging curated consumption; do
  mc mb --ignore-existing "local/$zone"
done
mc admin policy info local reloop-pipeline > /dev/null 2>&1 || mc admin policy create local reloop-pipeline /pipeline-policy.json
mc admin user add local "$MINIO_SPARK_ACCESS_KEY" "$MINIO_SPARK_SECRET_KEY"
mc admin policy attach local reloop-pipeline --user "$MINIO_SPARK_ACCESS_KEY" > /dev/null 2>&1 || true
mc ls local
echo "minio-init : zones et utilisateur de pipeline prêts"
