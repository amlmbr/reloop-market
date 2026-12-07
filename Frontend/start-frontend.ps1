# ReLoop Market : lance SEULEMENT les deux applications web (le Backend doit déjà tourner : Backend\start-backend.ps1).
#   powershell -ExecutionPolicy Bypass -File .\Frontend\start-frontend.ps1
# Exporte la boutique et le back-office (build de production) puis les sert sur http://localhost:8081 et http://localhost:8082.
$ErrorActionPreference = "Stop"
Set-Location (Split-Path $PSScriptRoot -Parent)
python scripts/up.py --frontend
