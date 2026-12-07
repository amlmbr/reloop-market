# Finalise le dossier avec Microsoft Word (automatisation COM) : met à jour le sommaire et tous les champs, enregistre le .docx, exporte le PDF et affiche le nombre de pages.
#   powershell -ExecutionPolicy Bypass -File docs\dossier\export_pdf.ps1
# Prérequis : Word installé (testé avec Office 16). Ordre complet : python docs/dossier/build_figures.py ; node docs/dossier/build_dossier.cjs ; ce script.
$ErrorActionPreference = "Stop"
$dir = Split-Path -Parent $MyInvocation.MyCommand.Path
$docx = Join-Path $dir "Dossier_technique_ReLoop_Market.docx"
$pdf = Join-Path $dir "Dossier_technique_ReLoop_Market.pdf"
$word = New-Object -ComObject Word.Application
$word.Visible = $false
$word.DisplayAlerts = 0
try {
    $doc = $word.Documents.Open($docx, $false, $false)
    $doc.Repaginate()
    foreach ($t in $doc.TablesOfContents) { $t.Update() }
    $doc.Fields.Update() | Out-Null
    $doc.Repaginate()
    $pages = $doc.ComputeStatistics(2)
    $doc.Save()
    $doc.ExportAsFixedFormat($pdf, 17)          # 17 = wdExportFormatPDF
    $doc.Close($false)
    "pages : $pages ; PDF : $pdf"
} finally {
    $word.Quit()
}
