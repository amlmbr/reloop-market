# Mode développement (rechargement à chaud) : la boutique sur http://localhost:8081. Le Backend doit déjà tourner.
#   powershell -ExecutionPolicy Bypass -File .\Frontend\start-frontend-dev.ps1          # boutique (client)
#   powershell -ExecutionPolicy Bypass -File .\Frontend\start-frontend-dev.ps1 admin    # back-office (port 8082)
param([ValidateSet("customer", "admin")][string]$App = "customer")
$ErrorActionPreference = "Stop"
Set-Location (Split-Path $PSScriptRoot -Parent)
if (-not (Test-Path node_modules)) { npm install }
$port = if ($App -eq "admin") { 8082 } else { 8081 }
npx --workspace "@reloop/$App" expo start --web --port $port
