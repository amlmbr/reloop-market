# ReLoop Market : lance TOUT le Backend (sans les applications web) : bases, Keycloak, passerelle, services métier, services innovants, Kafka, Spark, MinIO, Prometheus, Grafana.
#   powershell -ExecutionPolicy Bypass -File .\Backend\start-backend.ps1
$ErrorActionPreference = "Stop"
Set-Location (Split-Path $PSScriptRoot -Parent)
python scripts/up.py --backend
