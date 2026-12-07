# Arrête les conteneurs du Backend (les données sont conservées). Les applications web ne sont pas touchées.
$ErrorActionPreference = "Stop"
Set-Location (Split-Path $PSScriptRoot -Parent)
docker compose --profile core --profile data --profile observability --profile batch down
