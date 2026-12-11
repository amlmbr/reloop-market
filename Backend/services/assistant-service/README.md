# assistant-service — assistants interne (A6) et client, brouillons d'achat (A9), rapports, réceptions de stock

**Fonctions** : assistant interne du back-office (outils soumis aux droits de l'utilisateur, routes d'interface fermées, corpus de procédures avec rôles), assistant **client** séparé (`/v1/customer-assistant/*`, règles sans modèle), brouillons d'achat approuvables, rapports exportables, réceptions de stock (vérification avant rejeu), automatisations à déclenchement manuel (l'ordonnanceur reste `NOT_CONFIGURED`), routeur de modèles (Azure → Llama local, contexte et cache).

Service FastAPI (port `8007`, schéma PostgreSQL `assistant`). Azure Foundry en principe, **Llama local (Ollama) en secours**. Il agit **avec les droits de l'utilisateur** : le jeton Keycloak reçu est rejoué vers la passerelle ; il n'a aucun compte technique.

> **Azure/Foundry n'a jamais été exécuté** (aucun accès fourni) : état `NOT_CONFIGURED` tant que `FOUNDRY_*` est vide. Voir `docs/innovations/A6-assistant-interne/`.

| Chemin | Rôle |
|---|---|
| `app/main.py` | API (chat asynchrone, tâches, conversations, routes d'interface, accusés, brouillons d'achat, santé, métriques) |
| `app/agent.py`, `app/router.py`, `app/providers/` | boucle d'outils, politique Azure → local, adaptateurs |
| `app/tools.py`, `app/ui_routes.py`, `app/docs.py`, `app/proposals.py`, `app/repository.py` | outils (droits avant exposition), routes d'interface fermées, corpus avec droits, brouillons, accès base |
| `corpus/` | procédures de démonstration (Markdown avec rôles autorisés) |
| `db/migration/V1__assistant_schema.sql` | schéma (conversations, tâches, appels d'outils, actions, brouillons, journal) |
| `tests/unit/` | **336** tests sans réseau ni modèle (fournisseurs et passerelle scriptés ; vérifié le 2026-12-11) |

```bash
(cd Backend/services/assistant-service && ../../../.venv/Scripts/python -m pytest tests/unit -q)    # unitaires
python -m pytest tests/integration/assistant -q                                        # pile réelle + Llama local (lent à froid)
```

Configuration : variables `ASSISTANT_*` (voir `docker-compose.yml` et `.env.example`). Ollama doit tourner sur l'hôte avec `llama3.2:latest` ; le modèle n'est **jamais** téléchargé par le service.
