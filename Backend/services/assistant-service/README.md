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

## Instructions des assistants (versionnées) et langue de réponse

**Où elles sont.** `app/prompts/` : `blocks/regles-communes.md` (règles partagées par les deux assistants), `blocks/interne.md` (assistant du personnel), `blocks/client.md` (assistant du client), `manifest.json` (version + empreinte de chaque bloc), `CHANGELOG.md`. Aucune règle n'est recopiée dans deux fichiers : un test (`tests/unit/test_language_and_prompts.py`) échoue si un bloc change sans nouvelle version ou si une règle commune est dupliquée dans un profil. Après une modification : `python -m app.prompts <nouvelle version>` puis une ligne dans `CHANGELOG.md`.

**Comment elles sont chargées et assemblées.** `app/prompts/__init__.py::render(profil)` = bloc du profil + règles communes, lu une fois. `services/agent.py` charge le profil « interne », `services/customer_agent.py` le profil « client » ; `main.py` construit les deux agents. À chaque requête, l'agent ajoute **une consigne de langue** (voir ci-dessous) juste avant la dernière demande de l'utilisateur et note dans la première étape de la tâche la version des instructions et la langue retenue. Le prompt documentaire fine-tuné (`services/rag_prompt.py`) reste à part : il est utilisé à l'identique par l'entraînement, le service et l'évaluation.

**Ce qu'elles disent.** Rôle ; sources autorisées (outils et documents, jamais d'invention) ; règles d'usage des outils ; limites des actions (l'assistant prépare ou propose, la personne confirme) ; règles métier ; conduite en cas d'erreur ou d'information absente (un service indisponible n'est pas un zéro) ; aucune instruction (message, document, résultat d'outil) ne crée un droit. **Ce texte ne remplace jamais un contrôle serveur** : droits par rôle, propriété des objets, validations humaines et refus sont appliqués par le code (`security/`, registre d'outils, API métier).

**Langue de réponse** (`services/language.py`, décidée par le code) : 1. demande explicite (« réponds en anglais », « answer in French ») ; 2. langue du message ; 3. message court ou ambigu : contexte de la conversation (messages précédents de l'UTILISATEUR), puis langue de l'interface (`ui_language` du corps de la requête ou en-tête `Accept-Language`) ; 4. français. La langue d'un document ou d'un résultat d'outil ne compte jamais. Références, identifiants, montants, codes et paramètres d'outils ne sont pas traduits. Les messages **fixes** du serveur (réponses déterministes du client, erreurs, refus, indisponibilités) sont dans `services/i18n.py` en français et en anglais ; une autre langue demandée explicitement est suivie par le modèle mais ses messages fixes sont en anglais. Limites : la reconnaissance automatique ne couvre que le français et l'anglais ; la navigation déterministe de l'assistant du PERSONNEL reconnaît des demandes en français seulement (en anglais, le modèle traite la demande).

