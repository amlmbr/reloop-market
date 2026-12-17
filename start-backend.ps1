# ReLoop Market : lance tout le BACKEND (sans les applications web).
#   powershell -ExecutionPolicy Bypass -File .\start-backend.ps1
# Contenu : bases (PostgreSQL, MongoDB), Keycloak, services metier, passerelle, Kafka, Spark, MinIO, Airflow, Flink (apres publication de
# l'instantane batch), Mailpit (e-mails captes), Prometheus, Grafana. Donnees de demonstration chargees (relancable sans risque).
# Premiere fois : 25 a 40 minutes (construction des images). Ensuite : 3 a 5 minutes. Besoin d'environ 10 Go de memoire pour Docker.
# Options (transmises a scripts/up.py) : -- --no-seed (ne recharge pas les donnees)   -- --no-build (sans reconstruction)   -- --rebuild (reconstruit sans cache)
# Arreter : .\stop-all.ps1   (les donnees sont conservees)
$ErrorActionPreference = "Stop"
Set-Location $PSScriptRoot
$python = (Get-Command python).Source
# PowerShell 5.1 : quand la sortie est redirigee (*> ou 2>&1), "Stop" transforme un message NORMAL d'un programme sur stderr en erreur fatale. L'echec reel est donne par le code de sortie.
$ErrorActionPreference = "Continue"
& $python scripts/up.py --backend @args
exit $LASTEXITCODE
