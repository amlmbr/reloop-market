# docs/dossier/ : dossier technique

| Fichier | Rôle |
|---|---|
| `Dossier_technique_ReLoop_Market.docx` | **le dossier** (22 pages A4 mesurées avec Word le 2026-11-06 **avant** les annexes D et E (nombre de pages non remesuré) ; limite du sujet : 15 à 25) |
| `Dossier_technique_ReLoop_Market.pdf` | export PDF **de la version du 6 novembre : non régénéré** après les annexes D et E (aucun Word ni LibreOffice sur ce poste) |
| `figures/` | figures du dossier (SVG sources + PNG rendus) |
| `build_figures.py` | génère les figures (puis `render_figures.mjs` les rend en PNG avec Chromium) |
| `build_dossier.cjs`, `dossier_lib.cjs`, `dossier_part1.cjs` à `dossier_part4.cjs` (annexes D et E) | génèrent le .docx (bibliothèque `docx`) |

Régénérer : `python docs/dossier/build_figures.py`, puis `NODE_PATH=<dossier avec node_modules/docx> node docs/dossier/build_dossier.cjs`.
Le sommaire est un champ Word : l'ouvrir dans Word et mettre à jour les champs (le fichier fourni est déjà à jour). Le champ « Équipe » de la page de garde est à renseigner.
Contenu : toutes les affirmations renvoient à un ADR, à un test ou à un fichier de `docs/evidence/` ; les limites sont au chapitre 11.
