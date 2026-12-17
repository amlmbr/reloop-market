# ReLoop Market : lance seulement le FRONTEND (les deux applications web).
#   powershell -ExecutionPolicy Bypass -File .\start-frontend.ps1
# Exporte puis sert la boutique client (http://localhost:8081) et le back-office (http://localhost:8082).
# Prerequis : le backend doit deja tourner (.\start-backend.ps1), Node 22 ou plus.
# Arreter : .\stop-all.ps1
$ErrorActionPreference = "Stop"
Set-Location $PSScriptRoot
$python = (Get-Command python).Source
# PowerShell 5.1 : quand la sortie est redirigee (*> ou 2>&1), "Stop" transforme un message NORMAL d'un programme sur stderr en erreur fatale. L'echec reel est donne par le code de sortie.
$ErrorActionPreference = "Continue"
& $python scripts/up.py --frontend @args
exit $LASTEXITCODE
