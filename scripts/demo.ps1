<#
.SYNOPSIS
  Lance la démonstration complète : démarre l'application (si besoin), vérifie que tout répond, charge des données simulées, démarre une livraison en direct et ouvre les pages dans le navigateur.
.EXAMPLE
  .\scripts\demo.ps1                       # tout (données simulées + livraison de 10 minutes + ouverture des pages)
  .\scripts\demo.ps1 -SansDonnees          # sans recharger de données simulées
  .\scripts\demo.ps1 -Minutes 15           # trajet du livreur plus long
  .\scripts\demo.ps1 -SansNavigateur       # ne pas ouvrir les pages
Prérequis : Docker Desktop démarré. Les mots de passe sont dans IDENTIFIANTS-DEMO.local.md (jamais affichés ici) ; celui des comptes de démonstration est copié dans le presse-papiers.
#>
param([switch]$SansDonnees, [int]$Minutes = 10, [switch]$SansNavigateur, [switch]$SansLancement)
$ErrorActionPreference = 'Stop'
Set-Location (Split-Path -Parent $PSScriptRoot)
$py = '.venv\Scripts\python.exe'
function Etape($t) { Write-Host "`n=== $t" -ForegroundColor Cyan }

Etape "1. Docker Desktop"
docker info *> $null
if ($LASTEXITCODE -ne 0) {
  $exe = "$env:ProgramFiles\Docker\Docker\Docker Desktop.exe"
  if (Test-Path $exe) { Write-Host "Docker Desktop est arrêté : démarrage ..."; Start-Process $exe }
  for ($i = 0; $i -lt 60; $i++) { Start-Sleep -Seconds 5; docker info *> $null; if ($LASTEXITCODE -eq 0) { break } }
  docker info *> $null
  if ($LASTEXITCODE -ne 0) { throw "Docker Desktop ne répond pas : le démarrer à la main puis relancer ce script." }
}
Write-Host "Docker répond."

if (-not $SansLancement) {
  Etape "2. Application (tous les services, Airflow, Flink, Grafana, applications web)"
  & $py scripts\up.py --all --no-build --no-seed
  if ($LASTEXITCODE -ne 0) { throw "Le lancement a échoué (voir les messages ci-dessus)." }
}

Etape "3. Vérification de tous les services"
Start-Sleep -Seconds 20
& $py scripts\health_check.py
if ($LASTEXITCODE -ne 0) { Write-Host "Certains services ne répondent pas encore : attendre 1 minute puis relancer .\scripts\demo.ps1 -SansLancement" -ForegroundColor Yellow }

if (-not $SansDonnees) {
  Etape "4. Données simulées (commandes, livraisons, réparations avec réparateurs)"
  & $py scripts\demo_donnees.py donnees
  Write-Host "Historique simulé des 5 dernières semaines (courbes du tableau de bord) :"
  & $py scripts\demo_historique.py   # sans effet s'il est déjà chargé (message), --retirer pour le refaire
  $global:LASTEXITCODE = 0
}

Etape "5. Livraison en direct ($Minutes minutes) : le livreur se déplace sur la carte du client"
$log = Join-Path $env:TEMP 'reloop-livraison-demo.log'
$env:PYTHONIOENCODING = 'utf-8'
Start-Process -FilePath $py -ArgumentList @('scripts\demo_donnees.py', 'livraison', '--minutes', $Minutes) -RedirectStandardOutput $log -WindowStyle Hidden
$commande = $null
for ($i = 0; $i -lt 30 -and -not $commande; $i++) {
  Start-Sleep -Seconds 3
  if (Test-Path $log) { $m = Select-String -Path $log -Pattern 'commande (\d+)' | Select-Object -First 1; if ($m) { $commande = $m.Matches[0].Groups[1].Value } }
}
if (-not $commande) { Write-Host "La livraison n'a pas démarré : voir $log" -ForegroundColor Yellow } else { Write-Host "Commande $commande en cours de livraison." }

Etape "6. Pages de la démonstration"
$pages = @(
  @('Boutique (client)', 'http://localhost:8081'),
  @('Suivi du livreur (client)', $(if ($commande) { "http://localhost:8081/order/$commande" } else { 'http://localhost:8081/orders' })),
  @('Back-office', 'http://localhost:8082'),
  @('Livraisons (logistique)', 'http://localhost:8082/deliveries'),
  @('Réparateurs', 'http://localhost:8082/repairers'),
  @('Grafana : communications', 'http://localhost:13000/d/reloop-comms'),
  @('Grafana : alertes', 'http://localhost:13000/alerting/list'),
  @('Prometheus', 'http://localhost:19090/targets'),
  @('Keycloak', 'http://localhost:18080/admin/master/console/'),
  @('Mailpit (e-mails)', 'http://127.0.0.1:18025'),
  @('Airflow', 'http://127.0.0.1:18085'),
  @('Flink', 'http://127.0.0.1:18082'))
foreach ($pg in $pages) { Write-Host ("  {0,-30} {1}" -f $pg[0], $pg[1]) }
if (-not $SansNavigateur) { foreach ($pg in $pages) { Start-Process $pg[1]; Start-Sleep -Milliseconds 600 } }

$ligne = Get-Content .env | Where-Object { $_ -match '^SEED_USER_PASSWORD=' } | Select-Object -First 1
if ($ligne) { Set-Clipboard -Value (($ligne -replace '^SEED_USER_PASSWORD=', '').Trim('"')); Write-Host "`nMot de passe des comptes de démonstration copié dans le presse-papiers (Ctrl+V). Identifiants : IDENTIFIANTS-DEMO.local.md" }
Write-Host "`nScénarios : docs\scenarios-demo.md   Pannes : .\scripts\panne.ps1 -Liste   Questions de l'assistant : QUESTIONS-ASSISTANT-DEMO.txt" -ForegroundColor Green
