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

## Vue d'ensemble
| | |
|---|---|
| **Technologie** | Python 3.12 · FastAPI · **Ollama** (Llama 3.2 local) · PostgreSQL · corpus de procédures (RAG) |
| **Port · données** | 8007 · PostgreSQL, schéma `assistant` (conversations, tâches, brouillons, réceptions) |
| **Protocoles** | REST ; appelle les autres services **par la passerelle avec le jeton de l'utilisateur** |

### Pourquoi un modèle local
Les assistants lisent des **données personnelles** et métier : un modèle **local** (Ollama) évite d'envoyer ces données hors de la machine, fonctionne sans abonnement et reste **démontrable hors ligne**. Un second fournisseur (Azure AI Foundry) est prévu derrière la même interface.

### Méthode
- **Outils soumis aux droits** : l'assistant n'a **aucun pouvoir propre** ; chaque outil appelle l'API avec le **jeton de l'utilisateur**, donc un refus du serveur reste un refus.
- **Deux assistants séparés** : client (`/v1/customer-assistant`, ses commandes, livraisons, réparations, catalogue public) et interne (`/v1/assistant`, rapports, stock, plan d'achats, brouillons).
- **Aucune action sans validation** : les actions d'interface sont des **propositions** que l'utilisateur confirme ; les brouillons d'achat exigent une approbation humaine.
- **Historique** : `GET /v1/assistant/conversations` et `/v1/customer-assistant/conversations` (30 jours, visibles seulement par leur propriétaire) ; l'interface offre « Nouvelle conversation », « Historique » et « Nouvelle fenêtre ».
- **Instructions versionnées** et réponse dans la langue de l'utilisateur ; corpus de procédures filtré par rôle.
- **Mesures** : questions par public (`assistant_queries_total`), durée des réponses, appels au modèle, outils, appels vers les autres services (`assistant_downstream_calls_total`).

## Instructions des assistants (versionnées) et langue de réponse

**Où elles sont.** `app/prompts/` : `blocks/regles-communes.md` (règles partagées par les deux assistants), `blocks/interne.md` (assistant du personnel), `blocks/client.md` (assistant du client), `manifest.json` (version + empreinte de chaque bloc), `CHANGELOG.md`. Aucune règle n'est recopiée dans deux fichiers : un test (`tests/unit/test_language_and_prompts.py`) échoue si un bloc change sans nouvelle version ou si une règle commune est dupliquée dans un profil. Après une modification : `python -m app.prompts <nouvelle version>` puis une ligne dans `CHANGELOG.md`.

**Comment elles sont chargées et assemblées.** `app/prompts/__init__.py::render(profil)` = bloc du profil + règles communes, lu une fois. `services/agent.py` charge le profil « interne », `services/customer_agent.py` le profil « client » ; `main.py` construit les deux agents. À chaque requête, l'agent ajoute **une consigne de langue** (voir ci-dessous) juste avant la dernière demande de l'utilisateur et note dans la première étape de la tâche la version des instructions et la langue retenue. Le prompt documentaire fine-tuné (`services/rag_prompt.py`) reste à part : il est utilisé à l'identique par l'entraînement, le service et l'évaluation.

**Ce qu'elles disent.** Rôle ; sources autorisées (outils et documents, jamais d'invention) ; règles d'usage des outils ; limites des actions (l'assistant prépare ou propose, la personne confirme) ; règles métier ; conduite en cas d'erreur ou d'information absente (un service indisponible n'est pas un zéro) ; aucune instruction (message, document, résultat d'outil) ne crée un droit. **Ce texte ne remplace jamais un contrôle serveur** : droits par rôle, propriété des objets, validations humaines et refus sont appliqués par le code (`security/`, registre d'outils, API métier).

**Langue de réponse** (`services/language.py`, décidée par le code) : 1. demande explicite (« réponds en anglais », « answer in French ») ; 2. langue du message ; 3. message court ou ambigu : contexte de la conversation (messages précédents de l'UTILISATEUR), puis langue de l'interface (`ui_language` du corps de la requête ou en-tête `Accept-Language`) ; 4. français. La langue d'un document ou d'un résultat d'outil ne compte jamais. Références, identifiants, montants, codes et paramètres d'outils ne sont pas traduits. Les messages **fixes** du serveur (réponses déterministes du client, erreurs, refus, indisponibilités) sont dans `services/i18n.py` en français et en anglais ; une autre langue demandée explicitement est suivie par le modèle mais ses messages fixes sont en anglais. Limites : la reconnaissance automatique ne couvre que le français et l'anglais ; la navigation déterministe de l'assistant du personnel reconnaît le français et les tournures anglaises courantes ; les autres formulations sont traitées par le modèle.

**Garde-fou de langue** (`services/agent.py::_ensure_language`, `services/language_guard.py`). Si la réponse du modèle est nettement dans l'autre langue (français / anglais), une seule réécriture est demandée, **sans aucun outil** (aucune action métier possible) et avec la même classe de données que la conversation. Elle n'est retenue que si les nombres, identifiants, références, statuts, liens et sources sont identiques et si la présence d'une négation et d'une condition est conservée. **Si la réécriture est impossible** (modèle indisponible ou refus) **ou échoue à un contrôle**, la réponse d'origine est conservée et les limites de la réponse le disent. Ces contrôles comparent la forme, pas le sens : une reformulation fidèle en apparence peut rester inexacte.

**Mode du plan d'achats** (`services/agent.py::business_defaults`). Pour `get_purchase_plan` et `prepare_purchase_proposal`, le plan multi-pièces est le défaut. « Une pièce par dossier » n'est utilisé que si la personne le demande clairement (la demande la plus récente de la conversation l'emporte), et reste soumis aux droits de l'outil. La reconnaissance couvre des tournures françaises et anglaises usuelles ; une formulation non reconnue donne le plan multi-pièces. L'API HTTP des brouillons (`/v1/assistant/proposals`) garde son défaut historique `parts="single"` quand le champ est omis.

**Éditions du corpus** (`corpus/`, `corpus/en/`). Le français fait foi ; `corpus/en/` en est la traduction anglaise, mêmes identifiants, versions, sections, nombres et droits (test `tests/unit/test_answer_content.py`). Une traduction ne peut ni élargir les droits ni survivre à la suppression de l'original. Après toute modification d'un document français, mettre à jour sa traduction.

**Réponses documentaires composées par le code.** Question de procédure (assistant du personnel, français ou anglais) : recherche dans les documents que le rôle peut lire ; si un passage est assez proche (score sémantique d'au moins 0,58, ou, sans modèle d'embedding, 60 % des mots porteurs présents) et que le titre ne traite pas le cas contraire (« non conforme » pour une question sur « conforme »), le document de référence est présenté avec son titre et sa source ; sinon la réponse dit qu'aucune procédure n'a été trouvée. **La similarité ne prouve pas que le document répond** : voir la calibration et ses limites dans `docs/evidence/recette-interfaces-et-assistants/bilan-technique.md`. Demande mixte (« procédure et ouvre les alertes ») : la navigation passe par les règles et les droits, la procédure est ajoutée. « Comment fonctionne ReLoop ? » (assistant client) : sections du guide public et mention du paiement simulé, avec leurs sources. Aucun modèle ne rédige ces passages.

**Modèle de rédaction.** `reloop-rag` = `Qwen2.5-1.5B-Instruct` adapté par LoRA (`ml/`, ADR-027), poids hors dépôt. Il ne rédige plus les questions de procédure pure ; il reste utilisé pour les autres réponses documentaires en français, et son « je ne trouve pas » est remplacé par le document quand la recherche l'a trouvé.

**Approbation.** Les documents du corpus sont des documents de démonstration (`synthetic: true`), versionnés et réservés à des rôles : aucun champ ni circuit d'approbation n'existe. Leur traduction anglaise n'a été ni relue ni approuvée par une personne, et la réponse le dit.
