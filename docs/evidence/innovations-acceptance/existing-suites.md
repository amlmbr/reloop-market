# Tests existants rejoués sur la version recettée (2026-11-08)

| Suite | Résultat | Ce qu'elle prouve (et seulement cela) |
|---|---|---|
| `services/repairs-service` — `pytest` (unitaires) | **75 réussis** | fonctions pures : barème de correspondance, allocation exacte du plan d'achats (single et multi), lissage exponentiel, règles de recommandation (0 violation d'éligibilité sur 200 besoins aléatoires) ; **aucun réseau, aucune base** |
| `services/assistant-service` — `pytest tests/unit` | **97 réussis** | traduction des fournisseurs et routage avec **transport simulé** (jamais Azure), droits d'outils, table d'actions d'interface ; un modèle scripté, pas un vrai |
| `tests/integration/repairs` + `tests/integration/assistant` (pile réelle, Keycloak, PostgreSQL, Llama local) | **68 réussis en 11 min 13 s**, 0 ignoré | exemplaires (dont concurrence 8 → 1 et expiration par balayeur), cycle des réparations, A4, A5 multi-pièces, A8, assistant et brouillons A9 ; ces suites **purgent** les produits `RL-TST-*` (y compris `RL-TST-ACC-*`) : lancées **après** les captures |

Commandes : `cd services/repairs-service && ../../.venv/Scripts/python -m pytest -q` · `cd services/assistant-service && ../../.venv/Scripts/python -m pytest tests/unit -q` · `.venv/Scripts/python -m pytest tests/integration/repairs tests/integration/assistant -q`.

Remarque : le test d'intégration « action d'interface » de l'assistant se **saute** quand le petit modèle ne propose pas d'action (voir `test_assistant.py`) ; il n'a pas été sauté ce jour-là (formulation différente de Q4b), ce qui illustre le caractère non déterministe constaté en recette.
