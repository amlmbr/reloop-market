# Finalise le dossier avec Microsoft Word (automatisation COM) : met à jour le sommaire et tous les champs, enregistre le .docx, exporte le PDF et affiche le nombre de pages.
#   powershell -ExecutionPolicy Bypass -File docs\dossier\export_pdf.ps1
# Prérequis : Word installé (testé avec Office 16). Ordre complet : python docs/dossier/build_figures.py ; node docs/dossier/build_dossier.cjs ; ce script.
$ErrorActionPreference = "Stop"
$dir = Split-Path -Parent $MyInvocation.MyCommand.Path
[string]$docx = Join-Path $dir "Dossier_technique_ReLoop_Market.docx"   # [string] : chaîne simple, pas un objet PowerShell, pour Word
[string]$pdf = Join-Path $dir "Dossier_technique_ReLoop_Market.pdf"
function Step($name) { "{0:HH:mm:ss} {1}" -f (Get-Date), $name | Out-Host }   # montre où Word s'arrête s'il se bloque
$word = New-Object -ComObject Word.Application
$word.Visible = $false
$word.DisplayAlerts = 0
try {
    Step "ouverture"; $doc = $word.Documents.Open($docx, $false, $false)
    Step "sommaire et champs"; $doc.Repaginate()
    foreach ($t in $doc.TablesOfContents) { $t.Update() }
    $doc.Fields.Update() | Out-Null
    $doc.Repaginate()
    $pages = $doc.ComputeStatistics(2)
    Step "enregistrement"; $doc.Save()
    Step "export PDF"; $doc.ExportAsFixedFormat($pdf, 17)          # 17 = wdExportFormatPDF
    $doc.Close($false)
    Step "pages : $pages ; PDF : $pdf"
} finally {
    $word.Quit()
}
