# Backend/innovations : les services innovants

Ces services portent les **fonctionnalités innovantes** du projet, séparés des services métier de base (`../services/`).

| Service | Innovations | Techno | Données |
|---|---|---|---|
| `repairs-service/` | **A1** demandes de réparation · **A3** rapprochement automatique expliqué · **A4** recommandations · **A5** plan d'achats mono et multi-pièces · **A8** prévision de la demande | Python 3.12, FastAPI | schéma PostgreSQL `repairs` |
| `assistant-service/` | **A6** assistant interne (outils, sources, droits, actions d'interface, secours Llama) · **A9** brouillons d'achat approuvables (fournisseur simulé) | Python 3.12, FastAPI, Ollama | schéma PostgreSQL `assistant` |
| *(dans `../services/stock-service`)* | **A2** traçabilité des exemplaires | Java 21 | schéma `inventory` |
| *(documentation)* | les fiches A1 à A10 (besoin, statut réel, preuves, limites) et la matrice exigences → preuves sont dans [`docs/innovations/`](../../docs/innovations/README.md) | Markdown | — |

**A7 (extraction de fiches techniques) et A10 (fine-tuning) sont prévus, non développés.** Azure Foundry (A6) n'a jamais été exécuté (aucun accès).

Exécuter un service seul pour le développer : `cd Backend/innovations/repairs-service && ../../../.venv/Scripts/python -m pytest -q` (tests unitaires sans réseau). Preuves de fonctionnement sur la pile réelle : `docs/evidence/innovations-acceptance/RAPPORT.md`.
