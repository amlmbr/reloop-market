# Active (ou coupe) la COPIE des e-mails clients vers une vraie boîte Gmail, pour une démonstration.
#   powershell -ExecutionPolicy Bypass -File .\scripts\configure_real_email.ps1 -Enable     # vous tapez l'adresse et le mot de passe d'application
#   powershell -ExecutionPolicy Bypass -File .\scripts\configure_real_email.ps1 -Disable    # retour à la capture locale seule
#   powershell -ExecutionPolicy Bypass -File .\scripts\configure_real_email.ps1 -Status
#
# Avant : dans votre compte Google, activez la validation en deux étapes puis créez un « mot de passe d'application »
# (https://myaccount.google.com/apppasswords). Ce n'est PAS votre mot de passe Google.
# Le mot de passe est saisi ici, masqué, et écrit seulement dans .env (ignoré par git) : il n'est ni affiché ni envoyé ailleurs qu'à smtp.gmail.com.
# Les e-mails continuent d'arriver dans la boîte de test locale (http://127.0.0.1:18025) ; la copie réelle est plafonnée à 20 par heure.
# Pendant que c'est activé, les tests qui passent des commandes envoient aussi des copies (dans la limite horaire) : coupez avec -Disable après la démonstration.
param([switch]$Enable, [switch]$Disable, [switch]$Status)
$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $PSScriptRoot
$envFile = Join-Path $root ".env"
if (-not (Test-Path $envFile)) { throw ".env introuvable : lancez d'abord python scripts/setup.py" }
$keys = "ORDERS_REAL_SMTP_HOST", "ORDERS_REAL_SMTP_PORT", "ORDERS_REAL_SMTP_USER", "ORDERS_REAL_SMTP_PASSWORD", "ORDERS_REAL_SMTP_STARTTLS", "ORDERS_REAL_SMTP_FROM", "ORDERS_REAL_MAIL_TO"
function Remove-Keys { $kept = Get-Content $envFile | Where-Object { $line = $_; -not ($keys | Where-Object { $line -like "$_=*" }) }; Set-Content -Path $envFile -Value $kept -Encoding utf8 }
if ($Status -or (-not $Enable -and -not $Disable)) {
    $on = (Get-Content $envFile) -like "ORDERS_REAL_SMTP_HOST=?*"
    if ($on) { "Copie vers une boîte réelle : ACTIVÉE (destinataire et mot de passe non affichés)." } else { "Copie vers une boîte réelle : désactivée (capture locale seule)." }
    return
}
if ($Disable) {
    Remove-Keys
    "Désactivé. Relancez le service : docker compose --profile core up -d --no-deps orders-service"
    return
}
$address = Read-Host "Adresse Gmail qui envoie ET reçoit les copies"
if ($address -notmatch '^[^@\s]+@[^@\s]+\.[^@\s]+$') { throw "Adresse invalide." }
$secure = Read-Host "Mot de passe d'application Gmail (saisie masquée)" -AsSecureString
$plain = [System.Net.NetworkCredential]::new("", $secure).Password
if ($plain.Length -lt 8) { throw "Mot de passe trop court." }
Remove-Keys
Add-Content -Path $envFile -Encoding utf8 -Value @(
    "ORDERS_REAL_SMTP_HOST=smtp.gmail.com", "ORDERS_REAL_SMTP_PORT=587", "ORDERS_REAL_SMTP_USER=$address", "ORDERS_REAL_SMTP_PASSWORD=$plain",
    "ORDERS_REAL_SMTP_STARTTLS=true", "ORDERS_REAL_SMTP_FROM=$address", "ORDERS_REAL_MAIL_TO=$address")
$plain = $null
"Activé. Relancez le service pour appliquer : docker compose --profile core up -d --no-deps orders-service"
"Passez ensuite une commande dans la boutique : un message « [ReLoop démo] … » doit arriver dans la boîte (vérifiez aussi les courriers indésirables)."
