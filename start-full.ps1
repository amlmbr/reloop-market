# ReLoop Market : lance TOUTE l'application (backend complet + boutique client + back-office), en une commande.
#   powershell -ExecutionPolicy Bypass -File .\start-full.ps1
# Equivaut a .\start-backend.ps1 puis .\start-frontend.ps1.
# Adresses : boutique http://localhost:8081, back-office http://localhost:8082, Keycloak http://localhost:18080, Grafana http://localhost:13000,
#            Airflow http://127.0.0.1:18085, Flink http://127.0.0.1:18082, e-mails captes http://127.0.0.1:18025.
# Premiere fois : 25 a 40 minutes. Ensuite : 3 a 5 minutes. Arreter : .\stop-all.ps1   (les donnees sont conservees)
$ErrorActionPreference = "Stop"
Set-Location $PSScriptRoot
$python = (Get-Command python).Source
# PowerShell 5.1 : quand la sortie est redirigee (*> ou 2>&1), "Stop" transforme un message NORMAL d'un programme sur stderr en erreur fatale. L'echec reel est donne par le code de sortie.
$ErrorActionPreference = "Continue"
& $python scripts/up.py --all @args
exit $LASTEXITCODE
