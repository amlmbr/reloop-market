# Foundry — runbook de configuration, de publication et de retour arrière

> **Statut : NON EXÉCUTÉ.** Aucun compte, abonnement, région ni budget Azure n'a été fourni dans cette mission. Ce runbook décrit ce qu'il faudra faire ; rien n'a été créé ni payé.
> L'état affiché par l'application est donc `NOT_CONFIGURED` (jamais « prêt »), et l'assistant fonctionne en mode local (Llama via Ollama).

## 0. Ce qu'il faut obtenir d'un humain avant de commencer (périmètre payant)

| Élément | Pourquoi |
|---|---|
| Abonnement / groupe de ressources autorisés | aucune ressource n'est créée hors périmètre |
| Région et budget plafonné | coût des déploiements de modèles et des appels |
| Ressource Foundry / Azure OpenAI **déjà créée** et nom du **déploiement** de modèle | l'adaptateur appelle un déploiement existant |
| Mode d'authentification autorisé (identité managée, ou utilisateur développeur) | `FOUNDRY_AUTH=entra` ; la clé d'API reste un dernier recours |
| Rôle accordé à l'identité du service (ex. *Cognitive Services OpenAI User*) sur la ressource | principe du moindre privilège |

## 1. Configuration (sans secret dans Git)

1. Installer l'option Entra dans l'image du service si l'identité Entra est retenue : ajouter `azure-identity` à `Backend/innovations/assistant-service/requirements.txt` puis reconstruire l'image (non fait : dépendance volontairement facultative).
2. Renseigner `.env` (non versionné) : `FOUNDRY_ENDPOINT`, `FOUNDRY_DEPLOYMENT`, `FOUNDRY_API_VERSION`, `FOUNDRY_AUTH=entra`. Avec une clé (déconseillé) : `FOUNDRY_AUTH=api_key` et `FOUNDRY_API_KEY`.
3. `docker compose --profile core up -d --build assistant-service`.
4. L'état doit passer de `NOT_CONFIGURED` à `UNVERIFIED` (configuré, jamais appelé) : c'est volontaire.

## 2. Preuve : test de fumée (un humain le lance)

```bash
python scripts/foundry_smoke.py
```

Code 0 = une réponse **et** un appel d'outil ont réellement abouti ; seulement alors `GET /v1/assistant/status` affichera `READY` pour Azure. Code 2 = non configuré (aucun appel). Code 3 = configuré mais refusé/indisponible (cause sans secret).
À consigner dans `docs/innovations/A6-assistant-interne/evidence/` : date, version d'API, nom du déploiement, code de sortie. **Un fichier de configuration seul n'est pas une preuve de déploiement.**

## 3. Ce qui n'est PAS un « agent publié »

L'adaptateur appelle un déploiement de modèle avec appel de fonctions **exécutés par notre backend**. Publier une application d'agent Foundry (endpoint d'agent versionné) est une étape distincte, non réalisée :
vérifier d'abord que le SDK/API de l'expérience choisie (agents classiques ou Responses — ne pas les mélanger) supporte les outils nécessaires, créer l'agent depuis `agent.definition.json`, versionner, puis tester l'invocation publiée,
les outils, les sources et les droits. Le cloud ne peut pas appeler `localhost` : tout outil distant (MCP/OpenAPI) devrait être exposé de façon authentifiée, ce qui n'est pas fait.

## 4. Scénarios à rejouer avec Azure réel

Mêmes cas que `tests/integration/assistant` avec `ASSISTANT_PROVIDER_MODE=azure` : question commandes, procédure sourcée, action d'interface, brouillon d'achat ; puis couper Azure (révoquer le rôle ou bloquer le réseau) et vérifier
la bascule locale **sans rejouer d'action** (déjà couverte au niveau unitaire et par une simulation d'injoignabilité, voir `evidence/`).

## 5. Retour arrière

`ASSISTANT_PROVIDER_MODE=local` (ou vider `FOUNDRY_*`) puis redémarrer le service. Aucune donnée n'est stockée côté Foundry par ce chemin ; supprimer le déploiement côté Azure est une action humaine hors de ce dépôt.
