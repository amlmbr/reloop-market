#!/bin/sh
# Initialisation idempotente de MinIO : 4 zones du data lake, un compartiment SÉPARÉ `product-images` (ADR-038) et des comptes distincts à droits limités :
#   spark_pipeline   flux Spark continu : lit et écrit les 4 zones (ingestion et traitement sont UNE application Spark)
#   lake_reporting   rapports et consolidation batch : lit les 4 zones, écrit seulement `consumption`
#   lake_maintenance compaction et nettoyage Delta : lit/écrit staging, curated, consumption (jamais raw) ; non branché par défaut, réservé au runbook
#   lake_backup      sauvegarde du lac : lecture seule des 4 zones
#   catalog_images   catalog-service : lecture, écriture, suppression sur product-images seulement
#   images_backup    sauvegarde des médias : lecture seule de product-images
# Aucun compte du lac n'a de droit sur les images, et inversement. Un échec d'attachement d'une politique ARRÊTE ce script (aucun « || true ») : un compte sans politique n'est pas « prêt ».
set -eu
mc alias set local http://minio:9000 "$MINIO_ROOT_USER" "$MINIO_ROOT_PASSWORD" > /dev/null
for zone in raw staging curated consumption product-images; do
  mc mb --ignore-existing "local/$zone"
done

provision() {  # nom-de-politique fichier-de-politique identifiant secret
  policy="$1"; file="$2"; key="$3"; secret="$4"
  [ -n "$secret" ] || { echo "ECHEC : secret vide pour $key (lancez python scripts/setup.py)" >&2; exit 1; }
  mc admin policy create local "$policy" "$file" > /dev/null                      # recrée la politique : un fichier modifié est appliqué
  mc admin user add local "$key" "$secret" > /dev/null
  if ! mc admin policy attach local "$policy" --user "$key" > /tmp/attach.out 2>&1; then
    grep -qi "already" /tmp/attach.out || { cat /tmp/attach.out >&2; echo "ECHEC : la politique $policy n'a pas pu être attachée à $key" >&2; exit 1; }
  fi
  mc admin user info local "$key" --json | grep -q "$policy" || { echo "ECHEC : la politique $policy n'est pas visible sur $key après attachement" >&2; exit 1; }
  echo "  $key : $policy"
}

provision reloop-pipeline        /pipeline-policy.json       "$MINIO_SPARK_ACCESS_KEY"        "$MINIO_SPARK_SECRET_KEY"
provision reloop-lake-reporting  /reporting-policy.json      "$MINIO_REPORTING_ACCESS_KEY"    "$MINIO_REPORTING_SECRET_KEY"
provision reloop-lake-maintenance /maintenance-policy.json   "$MINIO_MAINTENANCE_ACCESS_KEY"  "$MINIO_MAINTENANCE_SECRET_KEY"
provision reloop-lake-backup     /lake-backup-policy.json    "$MINIO_LAKE_BACKUP_ACCESS_KEY"  "$MINIO_LAKE_BACKUP_SECRET_KEY"
provision reloop-product-images  /images-policy.json         "$MINIO_IMAGES_ACCESS_KEY"       "$MINIO_IMAGES_SECRET_KEY"
provision reloop-images-backup   /images-backup-policy.json  "$MINIO_IMAGES_BACKUP_ACCESS_KEY" "$MINIO_IMAGES_BACKUP_SECRET_KEY"
mc ls local
echo "minio-init : zones, comptes séparés (pipeline, rapports, maintenance, sauvegardes, images) et politiques vérifiés"
