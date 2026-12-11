# ReLoop Market : lance seulement le FRONTEND (les deux applications web).
#   powershell -ExecutionPolicy Bypass -File .\start-frontend.ps1
# Exporte puis sert la boutique client (http://localhost:8081) et le back-office (http://localhost:8082).
# Prerequis : le backend doit deja tourner (.\start-backend.ps1), Node 22 ou plus.
# Arreter : .\stop-all.ps1
$ErrorActionPreference = "Stop"
Set-Location $PSScriptRoot
python scripts/up.py --frontend @args
exit $LASTEXITCODE
