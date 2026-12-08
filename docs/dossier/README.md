# docs/dossier/ : dossier technique

| Fichier | Rôle |
|---|---|
| `Dossier_technique_ReLoop_Market.docx` | **le dossier** (23 pages A4 mesurées avec Word le 2026-12-08, annexes D, E et F comprises ; limite du sujet : 15 à 25) |
| `Dossier_technique_ReLoop_Market.pdf` | export PDF de la même version (2026-12-08) |
| `figures/` | figures du dossier (SVG sources + PNG rendus) |
| `build_figures.py` | génère les figures (puis `render_figures.mjs` les rend en PNG avec Chromium) |
| `build_dossier.cjs`, `dossier_lib.cjs`, `dossier_part1.cjs` à `dossier_part5.cjs` (annexes D, E et F) | génèrent le .docx (bibliothèque `docx`, version 9.16.2 utilisée le 2026-12-08) |
| `export_pdf.ps1` | avec Microsoft Word : met à jour le sommaire et les champs, exporte le PDF, affiche le nombre de pages |

Régénérer, dans cet ordre :

1. `python docs/dossier/build_figures.py`
2. `node docs/dossier/render_figures.mjs`
3. `NODE_PATH=<dossier node_modules contenant docx> node docs/dossier/build_dossier.cjs`
4. `powershell -ExecutionPolicy Bypass -File docs\dossier\export_pdf.ps1` (une minute environ)

Si l'étape 4 dépasse quelques minutes, Word est bloqué sans fenêtre : arrêter le script et le processus `WINWORD` qu'il a lancé, puis recommencer. Vu le 2026-12-08 avec la version précédente du script ; la cause n'est pas établie. La version actuelle affiche chaque étape et a abouti deux fois de suite.

Le champ « Équipe » de la page de garde est à renseigner.
Contenu : toutes les affirmations renvoient à un ADR, à un test ou à un fichier de `docs/evidence/` ; les limites sont au chapitre 11.
