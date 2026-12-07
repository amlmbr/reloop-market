# Preuves de la recette A1–A10 (2026-11-08)

Rapport et matrice : [RAPPORT.md](RAPPORT.md). Ce dossier ne contient aucun jeton ni secret.

## Contenu
| Fichier | Rôle |
|---|---|
| `A1.json` … `A10.json`, `T.json` | Une preuve par innovation (`T` = parcours transversal) : **contrôles** (attendu / observé / ok), **appels HTTP** expurgés (rôle, méthode, cible, paramètres, code HTTP, durée, extrait de réponse), notes et limites. Les erreurs sont conservées avec leur code (403 = refus d'accès, jamais une liste vide). |
| `summary.json` | Compte des contrôles du dernier passage. |
| `version.json` | Version testée : images Docker (id, date), empreinte des sources Python **comparée au code dans les conteneurs**, dates des sources Java et des exports web, modèle Ollama. |
| `ui-observations.json` | Ce que le navigateur a réellement fait (rail de recommandations, plan multi-pièces, brouillon, action de l'assistant → URL obtenue). |
| `captures/*.png` | 13 captures réelles (Chromium, 1440 px ; 390 px pour le mobile) des applications exportées sur la pile réelle. |
| `existing-suites.md` | Tests existants rejoués sur la même version et ce que chacun prouve. |
| `cleanup.json` | Nettoyage des données de recette (dossiers annulés, brouillons rejetés). |

Les réponses d'API sont **expurgées** (clés `token`, `secret`, `password`, `authorization`, `api_key` remplacées ; listes bornées à 8 éléments ; chaînes à 500 caractères). Les identifiants de dossiers, d'exemplaires et de brouillons sont conservés : ils servent à retrouver la preuve.

## Rejouer
Prérequis : pile Docker démarrée (`python scripts/up.py` ou `docker compose --profile core --profile data up -d`), Ollama lancé avec `llama3.2:latest` (A6), applications web exportées et servies (`npm run export:web -w @reloop/customer -w @reloop/admin` ; `npx serve -s apps/customer/dist -l 8081` et `npx serve -s apps/admin/dist -l 8082`).

```bash
.venv/Scripts/python scripts/acceptance_version.py
```
```bash
.venv/Scripts/python scripts/acceptance_innovations.py
```
```bash
.venv/Scripts/python scripts/acceptance_innovations.py A3 A5 T
```
```bash
.venv/Scripts/python scripts/acceptance_a6_extra.py
```
```bash
cd tests/e2e && node --env-file=../../.env shots-acceptance.mjs
```
```bash
.venv/Scripts/python scripts/acceptance_cleanup.py
```
- `acceptance_innovations.py` sans argument joue A1…A10 puis le parcours transversal (≈ 15 min ; A6 attend le modèle local, A3 ≈ 4 min à cause du cycle de 30 s de la surveillance). `--no-cleanup` conserve les dossiers de recette. Chaque passage utilise une **référence unique** (`RUN`, ex. `ACC11081106A070`) : modèles « Machine <RUN>-… », produits `RL-TST-ACC-*`.
- `acceptance_a6_extra.py` ajoute les variantes de formulation de la question « ouvre une liste filtrée » à `A6.json`.
- `shots-acceptance.mjs` lit les identifiants dans `A1.json`, `A6.json` et `T.json` : rejouer d'abord `acceptance_innovations.py`.
- Contrairement aux suites `tests/integration/*`, ces scripts **ne purgent pas** les données communes (`purge_test_data`) ; ils annulent seulement leurs propres dossiers (`acceptance_cleanup.py`).

## Ce que le script ne fait pas
Il ne démarre ni ne reconstruit aucune image (vérifier d'abord `version.json`) ; il n'appelle jamais Azure/Foundry (`scripts/foundry_smoke.py` est lancé et doit sortir en code 2) ; il ne contacte aucun fournisseur. Une seule écriture hors API : l'échéance d'un brouillon **de test** est avancée en base pour observer l'état `EXPIRED` (A9), et plusieurs relevés SQL en lecture seule servent de preuve complémentaire de persistance.
