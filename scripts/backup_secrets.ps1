# Sauvegarde des SECRETS (fichier .env) par un circuit SÉPARÉ de la sauvegarde des données.
#   powershell -ExecutionPolicy Bypass -File .\scripts\backup_secrets.ps1 -Out D:\coffre
# Le contenu est chiffré avec la protection de données de Windows (DPAPI) : seul CE compte Windows, sur CETTE machine, peut le relire. C'est une sauvegarde contre la perte du fichier,
# pas un coffre partagé : pour un secours entre machines ou personnes, utilisez le coffre de mots de passe de l'organisation (non fourni ici).
# Restauration : -Restore -In <fichier .dpapi>  (écrit .env.restauré à côté, sans écraser .env).
param([string]$Out = (Join-Path $PSScriptRoot "..\backups\secrets"), [string]$In, [switch]$Restore)
$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $PSScriptRoot
$envFile = Join-Path $root ".env"
if ($Restore) {
    if (-not $In) { throw "-In <fichier .dpapi> requis" }
    $secure = (Get-Content $In -Raw) | ConvertTo-SecureString
    $plain = [System.Net.NetworkCredential]::new("", $secure).Password
    $target = Join-Path $root ".env.restauré"
    Set-Content -Path $target -Value $plain -Encoding utf8
    "Restauré dans $target (comparez-le à .env avant de le renommer ; .env n'a pas été modifié)."
    return
}
New-Item -ItemType Directory -Force -Path $Out | Out-Null
$stamp = Get-Date -Format "yyyyMMddTHHmmss"
$secure = ConvertTo-SecureString -String (Get-Content $envFile -Raw) -AsPlainText -Force
$file = Join-Path $Out "env-$stamp.dpapi"
$secure | ConvertFrom-SecureString | Set-Content -Path $file -Encoding ascii
"Sauvegarde chiffrée : $file (contenu non affiché). Empreinte SHA-256 du fichier : $((Get-FileHash $file -Algorithm SHA256).Hash)"
