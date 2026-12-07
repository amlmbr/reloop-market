# Preuves A6 (assistant, secours local) — 2026-11-06

| Fichier | Ce que c'est | Réserve |
|---|---|---|
| `bascule-azure-injoignable-20261106.txt` | sortie de `scripts/demo_azure_indisponible.py` : point d'accès Foundry **volontairement fermé** → bascule vers Llama, mode dégradé, aucune action rejouée, **aucun brouillon créé sur une question de procédure** | simulation d'indisponibilité ; **pas un appel Azure** |
| `eval_assistant_20261106.json` | 10 cas de comportement avec le vrai Llama local (9/10 conformes) | un seul passage ; non déterministe |
| `../../../docs/evidence/assistant-integration-20261106T180156Z.txt` | intégration assistant + réparations sur la pile réelle (56 réussis) | Azure absent par construction |
| `../../../docs/evidence/assistant-e2e-admin-20261106.txt`, `…-customer-…` | suites navigateur (45 + 48) | le modèle local peut faire ignorer un scénario (skip explicite) |
| `../../../docs/evidence/assistant-tests-static+unit+contract-20261106T175924Z.txt` | statique + unitaire (dont 97 tests assistant-service) + contrat | — |

**Aucune preuve Azure n'existe** : ni appel réussi, ni déploiement, ni agent publié. `python scripts/foundry_smoke.py` sans configuration sort en code 2 (`NOT_CONFIGURED`) sans rien appeler.
