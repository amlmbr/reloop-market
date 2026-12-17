# ReLoop Market : lance TOUT en une commande (Backend dans Docker + applications web).
#   powershell -ExecutionPolicy Bypass -File .\start-all.ps1
# Ã‰tapes : secrets locaux (.env) -> environnement Python -> conteneurs (bases, Keycloak, services, Kafka, Spark, Grafana...) -> donnÃ©es de dÃ©monstration -> boutique (8081) et back-office (8082).
# PremiÃ¨re fois : 25 Ã  40 minutes (construction des images). Ensuite : 2 Ã  3 minutes.
$ErrorActionPreference = "Stop"
Set-Location $PSScriptRoot
$python = (Get-Command python).Source
# PowerShell 5.1 : quand la sortie est redirigee (*> ou 2>&1), "Stop" transforme un message NORMAL d'un programme sur stderr en erreur fatale. L'echec reel est donne par le code de sortie.
$ErrorActionPreference = "Continue"
& $python scripts/up.py --all
exit $LASTEXITCODE
