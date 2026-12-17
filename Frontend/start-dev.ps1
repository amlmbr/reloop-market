# Mode développement (rechargement à chaud) : la boutique sur http://localhost:8081. Le Backend doit déjà tourner.
#   powershell -ExecutionPolicy Bypass -File .\Frontend\start-dev.ps1          # boutique (client)
#   powershell -ExecutionPolicy Bypass -File .\Frontend\start-dev.ps1 admin    # back-office (port 8082)
param([ValidateSet("customer", "admin")][string]$App = "customer")
$ErrorActionPreference = "Stop"
Set-Location (Split-Path $PSScriptRoot -Parent)
# PowerShell 5.1 : quand la sortie est redirigee (*> ou 2>&1), "Stop" transforme un message NORMAL d'un programme sur stderr en erreur fatale. L'echec reel est donne par le code de sortie.
$null = Get-Command npm, npx
$ErrorActionPreference = "Continue"
if (-not (Test-Path node_modules)) { npm install; if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE } }
$port = if ($App -eq "admin") { 8082 } else { 8081 }
npx --workspace "@reloop/$App" expo start --web --port $port
exit $LASTEXITCODE
