#!/bin/sh
# Initialisation idempotente de MinIO : 4 zones du data lake + utilisateur de pipeline à droits limités à ces zones,
# PUIS un compartiment SÉPARÉ `product-images` (photographies de produits envoyées depuis le back-office) avec son propre utilisateur, limité à ce compartiment (ADR-038).
# Le compte du pipeline n'a aucun droit sur les images ; le compte des images n'a aucun droit sur le lac.
set -eu
mc alias set local http://minio:9000 "$MINIO_ROOT_USER" "$MINIO_ROOT_PASSWORD" > /dev/null
for zone in raw staging curated consumption; do
  mc mb --ignore-existing "local/$zone"
done
mc admin policy info local reloop-pipeline > /dev/null 2>&1 || mc admin policy create local reloop-pipeline /pipeline-policy.json
mc admin user add local "$MINIO_SPARK_ACCESS_KEY" "$MINIO_SPARK_SECRET_KEY"
mc admin policy attach local reloop-pipeline --user "$MINIO_SPARK_ACCESS_KEY" > /dev/null 2>&1 || true
mc mb --ignore-existing local/product-images
mc admin policy info local reloop-product-images > /dev/null 2>&1 || mc admin policy create local reloop-product-images /images-policy.json
mc admin user add local "$MINIO_IMAGES_ACCESS_KEY" "$MINIO_IMAGES_SECRET_KEY"
mc admin policy attach local reloop-product-images --user "$MINIO_IMAGES_ACCESS_KEY" > /dev/null 2>&1 || true
mc ls local
echo "minio-init : zones, utilisateur de pipeline et compartiment d'images prêts"
