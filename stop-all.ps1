# Arrête TOUT (conteneurs + applications web). Les données (volumes Docker) sont conservées.
#   powershell -ExecutionPolicy Bypass -File .\stop-all.ps1
$ErrorActionPreference = "Stop"
Set-Location $PSScriptRoot
$python = (Get-Command python).Source
# PowerShell 5.1 : quand la sortie est redirigee (*> ou 2>&1), "Stop" transforme un message NORMAL d'un programme sur stderr en erreur fatale. L'echec reel est donne par le code de sortie.
$ErrorActionPreference = "Continue"
& $python scripts/up.py --down
exit $LASTEXITCODE
