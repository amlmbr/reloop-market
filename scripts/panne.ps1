<#
.SYNOPSIS
  Provoque (et répare) une panne de démonstration : arrête ou relance un composant de la plateforme, dit quoi observer.
.EXAMPLE
  .\scripts\panne.ps1 -Liste                          # tous les composants possibles
  .\scripts\panne.ps1 spark arreter                   # arrête Spark ; Grafana : « Pipeline de données bloqué »
  .\scripts\panne.ps1 spark demarrer                  # relance Spark et attend qu'il soit en bonne santé
  .\scripts\panne.ps1 paiement arreter ; .\scripts\panne.ps1 paiement demarrer
  .\scripts\panne.ps1 -Etat                           # état de tous les conteneurs du projet
  .\scripts\panne.ps1 -Reparer                        # relance TOUT ce qui est arrêté (fin de démonstration)
Les données ne sont jamais perdues (volumes). Jamais de « docker compose down -v ». PostgreSQL et MongoDB ne sont pas proposés : tout tomberait.
#>
param(
  [Parameter(Position = 0)][string]$Composant,
  [Parameter(Position = 1)][ValidateSet('arreter', 'demarrer', 'redemarrer')][string]$Action,
  [switch]$Liste, [switch]$Etat, [switch]$Reparer
)
$ErrorActionPreference = 'Stop'
$p = 'reloop-market'
# alias -> conteneur, ce qu'on observe
$catalogue = [ordered]@{
  'commandes'   = @('orders-service-1',        "Service des commandes : alerte « Service hors service » (30 s), e-mail dans Mailpit ; une commande ne peut plus être passée")
  'paiement'    = @('payment-service-1',       "Paiement : alerte « Service hors service » ; une commande reste « en attente de paiement » puis se termine seule au retour")
  'stock'       = @('stock-service-1',         "Stock : alerte « Service hors service » ; les commandes sont refusées proprement")
  'catalogue'   = @('catalog-service-1',       "Catalogue : alerte ; la boutique signale « catalogue indisponible »")
  'reparations' = @('repairs-service-1',       "Réparations : alerte ; Mes réparations et l'annuaire des réparateurs sont indisponibles")
  'assistant'   = @('assistant-service-1',     "Assistant : alerte ; le bouton Assistant répond « indisponible »")
  'spark'       = @('spark-streaming-1',       "Spark : alerte « Pipeline de données bloqué » (1 min), Airflow : surveillance du flux en rouge, retard Kafka qui monte ; au retour il rattrape tout (1 à 3 min)")
  'airflow'     = @('airflow-scheduler-1',     "Airflow : alerte « Ordonnanceur Airflow sans battement » ; plus aucune exécution planifiée")
  'flink'       = @('flink-taskmanager-1',     "Flink : alerte « Job Flink arrêté » ; les alertes de stock en continu ne se mettent plus à jour")
  'kafka'       = @('kafka-1',                 "Kafka : les services continuent, les événements s'accumulent dans l'outbox (alerte après 1 min) et partent au retour, une seule fois")
  'minio'       = @('minio-1',                 "MinIO : Spark et les rapports ne peuvent plus écrire, les photos disparaissent ; tout reprend au retour")
  'keycloak'    = @('keycloak-1',              "Keycloak : plus aucune connexion (les sessions ouvertes tiennent quelques minutes)")
  'emails'      = @('notification-worker-1',   "Worker d'e-mails : alerte « Worker de notifications arrêté » ; les e-mails d'alerte restent en file")
  'passerelle'  = @('api-gateway-1',           "Passerelle : toutes les applications perdent l'API")
  'grafana'     = @('grafana-1',               "Grafana : plus de tableaux de bord ni d'alertes (à éviter si l'on veut montrer l'alerte)")
}
function Nom($c) { "$p-$($catalogue[$c][0])" }
function Attendre-Sante($nom) {
  Write-Host "  attente de la santé de $nom ..." -NoNewline
  for ($i = 0; $i -lt 60; $i++) {
    $s = docker inspect --format '{{if .State.Health}}{{.State.Health.Status}}{{else}}{{.State.Status}}{{end}}' $nom 2>$null
    if ($s -eq 'healthy' -or $s -eq 'running') { Write-Host " $s" -ForegroundColor Green; return }
    Start-Sleep -Seconds 5; Write-Host '.' -NoNewline
  }
  Write-Host ' toujours pas prêt (voir « docker logs ' $nom '»)' -ForegroundColor Yellow
}

if ($Liste -or (-not $Composant -and -not $Etat -and -not $Reparer)) {
  Write-Host "Composants (alias) :" -ForegroundColor Cyan
  foreach ($k in $catalogue.Keys) { '{0,-12} {1}' -f $k, $catalogue[$k][1] }
  Write-Host "`nUsage : .\scripts\panne.ps1 <alias> arreter|demarrer|redemarrer   (-Etat, -Reparer, -Liste)"
  return
}
if ($Etat) { docker ps -a --filter "name=$p-" --format 'table {{.Names}}\t{{.Status}}'; return }
if ($Reparer) {
  $arretes = docker ps -a --filter "name=$p-" --filter "status=exited" --format '{{.Names}}' | Where-Object { $_ -notmatch 'migrate|flyway|init|grpc-certs|db-grants|seed|kafka-init|minio-init|mongo-init' }
  foreach ($n in $arretes) { Write-Host "relance de $n"; docker start $n | Out-Null }
  foreach ($n in $arretes) { Attendre-Sante $n }
  Write-Host "Terminé. Vérifier : .venv\Scripts\python scripts\health_check.py" -ForegroundColor Green
  return
}
if (-not $catalogue.Contains($Composant)) { throw "Composant inconnu : $Composant. Voir .\scripts\panne.ps1 -Liste" }
if (-not $Action) { throw "Indiquer l'action : arreter, demarrer ou redemarrer" }
$nom = Nom $Composant
switch ($Action) {
  'arreter'    { Write-Host "ARRÊT de $nom" -ForegroundColor Yellow; docker stop -t 5 $nom | Out-Null
                 Write-Host "À observer : $($catalogue[$Composant][1])" -ForegroundColor Cyan
                 Write-Host "Grafana : http://localhost:13000/alerting/list   Mailpit : http://127.0.0.1:18025   Retour : .\scripts\panne.ps1 $Composant demarrer" }
  'demarrer'   { Write-Host "DÉMARRAGE de $nom" -ForegroundColor Green; docker start $nom | Out-Null; Attendre-Sante $nom }
  'redemarrer' { Write-Host "REDÉMARRAGE de $nom" -ForegroundColor Yellow; docker restart $nom | Out-Null; Attendre-Sante $nom }
}
