# A6 — Assistant Foundry et outils

**Statut dans le projet ReLoop : ASSISTANT + SECOURS LOCAL LLAMA IMPLÉMENTÉS ET VÉRIFIÉS ; AZURE/FOUNDRY : ADAPTATEUR TESTÉ PAR SIMULATION, JAMAIS EXÉCUTÉ (BLOQUÉ).**

## Carte de repérage (état du 2026-11-20, après la refonte des paquets)

| Rubrique | Contenu |
|---|---|
| Besoin métier | Un assistant interne qui répond avec des sources et des droits, et propose des actions d'interface sûres. |
| Service responsable | `assistant-service` (innovation, FastAPI, schéma `assistant`). |
| Fichiers et fonctions | `Backend/services/assistant-service/app/routers/assistant.py` · `Backend/services/assistant-service/app/services/agent.py` (`Agent.run`, `pseudo_call`, `exposed_tools`) · `Backend/services/assistant-service/app/services/tools.py` (`build_registry` : 10 outils) · `Backend/services/assistant-service/app/services/router.py` (`ProviderRouter`) · `Backend/services/assistant-service/app/clients/providers/ollama.py`, `foundry.py` · `Backend/services/assistant-service/app/clients/gateway.py` · `Backend/services/assistant-service/app/services/ui_routes.py`, `intents.py` |
| Contrat | OpenAPI tag `assistant` (`/v1/assistant/*`) ; actions d'interface = routes d'un catalogue validé (`GET /v1/assistant/ui-routes`), accusées par `POST …/actions/{id}/ack`. |
| Données | `assistant.conversations`, `messages`, `tasks`, `tool_calls`, `ui_actions`, `provider_events` ; rétention 30 jours ; corpus de 4 procédures Markdown (`corpus/`). |
| Droits | `admin`, `catalog_manager`, `analyst`, `logistics`, `sales` (jamais un client). Chaque outil rejoue **le jeton de l'utilisateur** vers la passerelle : droits et contrôle d'objet de l'utilisateur, aucun compte technique. |
| Outils : nature | **Fonctions internes typées** (`ToolSpec`) qui font des **appels d'API** par la passerelle ; **aucun outil MCP n'est exposé** (voir `docs/architecture/roadmap-extensions.md`). |
| Fournisseurs et bascule | Mode `auto` : Foundry d'abord (jamais exécuté, état `NOT_CONFIGURED` sans configuration valide), puis **Llama local `llama3.2:latest` via Ollama** (modèle réellement utilisé). Bascule : une nouvelle tentative, attente d'un `Retry-After` ≤ 8 s, disjoncteur après 3 échecs puis sonde après 60 s (`core/config.py`). **Constat du 2026-11-20** (`GET /v1/assistant/status`, `docs/evidence/refonte-structure-20261120/13-assistant-status.txt`) : Azure `NOT_CONFIGURED` (« FOUNDRY_AUTH=entra mais le paquet azure-identity n'est pas installé ») ; local `READY`, modèle `llama3.2:latest`, réponse en français et appel d'outil testés en 13,2 s. |
| Scénario de démonstration | Back-office → Assistant : « Quelles pièces manquent pour mes dossiers ? » puis « ouvre les commandes de la semaine » (action d'interface avec accusé). |
| Preuves | 165 tests unitaires ; `tests/integration/assistant` (31) ; `scripts/eval_assistant.py` (9 cas conformes sur 10) ; `docs/evidence/innovations-acceptance/A6.json`. |
| Limites | Azure/Foundry **jamais exécuté** ; pas de streaming ; recherche sémantique `bge-m3` et rédaction documentaire par `reloop-rag` (ADR-027) ; le petit modèle local reste non déterministe (voir `evaluation.md`). |


## Réalisation (preuves et limites)

- Code : `Backend/services/assistant-service/` (FastAPI, PostgreSQL schéma `assistant`), routeur Azure → Llama local, registre d'outils, mémoire, actions d'interface, brouillons d'achat (A9) ; interface `Frontend/apps/admin/src/pages/AssistantPage.tsx`.
- Vérifié : 94 tests unitaires ; 17 tests d'intégration sur la pile réelle avec le VRAI Llama (`llama3.2:latest` via Ollama de l'hôte) ; e2e navigateur ; bascule Azure injoignable → local constatée sur la pile réelle (voir `evidence/`).
- Bloqué : aucun accès Azure fourni → pas de déploiement Foundry, pas d'agent publié, pas d'appel Azure réel. État affiché : `NOT_CONFIGURED`. Définition d'agent et runbook : `foundry/`.
- Limites : streaming non implémenté (tâche asynchrone interrogée) ; recherche sémantique `bge-m3` avec repli sur les mots-clés (ADR-027) ; le petit modèle local peut mal formuler (voir `evaluation.md`).

- **Approvisionnement multi-pièces et navigation fiable (2026-11-08)** : `get_repair` expose la pièce principale et les catégories complémentaires ; `get_purchase_plan` et `prepare_purchase_proposal` utilisent le calcul multi-pièces par défaut ; nouvel outil `get_repair_procurement` (un dossier : pièces déjà couvertes par le stock, achats proposés, brouillons et leur statut). Les demandes de navigation **explicites** (« Affiche les commandes en échec aujourd'hui ») sont reconnues par des règles (`app/intents.py`) et traduites en action structurée (route connue, filtres typés validés, droits vérifiés avant toute proposition) ; ambiguës : une question ; interdites : refus, aucune action ; le modèle ne rédige que la confirmation (repli déterministe). L'interface confirme **après** exécution en comparant l'adresse réellement atteinte. Mesures : `docs/evidence/innovations-acceptance/A6-navigation.json` (10/10 formulations, dont les 5 qui n'aboutissaient qu'1 fois sur 5), spec navigateur `admin-assistant-navigation.spec.ts` (8/8).

> Le reste de ce fichier reprend la fiche d'origine (spécification) ; seule cette section décrit ce qui a réellement été fait et vérifié.

## Besoin métier

Faciliter l’accès aux documents et aux données vivantes, puis guider l’utilisateur dans les pages de ReLoop.

## Fonctionnalités

- Agent défini/versionné dans Foundry puis publié selon capacités du compte.
- Façade FastAPI, mémoire persistante, registre d’outils et contrôle des droits.
- RAG sourcé, API pour stock/commandes, état de fraîcheur.
- Actions UI : ouvrir, filtrer, sélectionner, préremplir un brouillon.
- Azure principal et agent local Ollama/Llama de secours, avec mêmes règles.

## Intégration et propriété

assistant-service côté backend ; Keycloak pour utilisateur, identité Azure autorisée pour Foundry. Tools exécutés côté application pour éviter une dépendance à l’accès cloud au localhost. Voir commun/.

## Règles essentielles

- Aucun secret Azure dans Expo.
- Droits appliqués avant récupération documentaire et appel d’outil.
- Navigation par route_id autorisé ; aucun JavaScript arbitraire.
- Confirmation liée à une action précise pour les écritures qui l’exigent.
- L’assistant attend l’accusé frontend avant d’affirmer qu’une page s’est ouverte.

## Vérifications à réaliser

- Sources vérifiables et données API réelles.
- Fausse instruction dans un document ignorée.
- Droits et propriété des conversations.
- Timeout Azure puis local, aucune action rejouée.
- Action UI autorisée exécutée, route inconnue refusée.

## Relations

Consulte A1–A5/A7/A8 et prépare les étapes de A9. A10 est indépendant et optionnel.

## Scénario de démonstration

Demander les commandes en échec aujourd’hui, puis leur affichage filtré. Provoquer un incident réseau contrôlé et poursuivre avec le provider local visible.

## Suivi à renseigner pendant le développement

- Code et migrations : chemins à compléter après création réelle.
- Contrats : chemins et versions à compléter.
- Données de test : provenance et caractère synthétique à documenter.
- Résultats : mesures réelles et limites à consigner.
- Preuves : captures/logs expurgés uniquement lorsqu’ils existent.

Lire le prompt global et les documents communs avant implémentation.

