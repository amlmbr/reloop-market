# Arrête TOUT (conteneurs + applications web). Les données (volumes Docker) sont conservées.
#   powershell -ExecutionPolicy Bypass -File .\stop-all.ps1
$ErrorActionPreference = "Stop"
Set-Location $PSScriptRoot
python scripts/up.py --down
