# A6 — Architecture de l'assistant (Azure Foundry en principe, Llama local en secours)

Décision et raisons du découpage : `docs/adr/ADR-011-assistant-et-recommandations.md`. Ce document décrit ce qui est **réellement construit** ; la cible générale reste dans `../commun/ARCHITECTURE.md`.

```
Navigateur (back-office)  ──Bearer Keycloak──►  Passerelle (/v1/assistant/**)  ──►  assistant-service (8007)
   │ chat + sondage de tâche                                                         │
   │ accusé d'action d'interface                                                     ├─ Agent (boucle : modèle → outils → réponse sourcée)
   │                                                                                 ├─ ProviderRouter ──► Azure/Foundry (Entra, ou clé d'API) ── NOT_CONFIGURED tant que non fourni
   │                                                                                 │                └──► Ollama de l'hôte (llama3.2:latest) — secours
   │                                                                                 ├─ Outils (registre fermé) ──► passerelle, AVEC le jeton de l'utilisateur
   │                                                                                 └─ PostgreSQL schéma `assistant` (conversations, tâches, appels d'outils, actions, brouillons)
```

## Composants (chemins `Backend/services/assistant-service/app/`)

| Fichier | Rôle |
|---|---|
| `main.py` | API : `status`, `chat` (202 + `Idempotency-Key`), `tasks`, `conversations`, `ui-routes`, `actions/{id}/ack`, `proposals/*`, santé, métriques |
| `agent.py` | boucle d'outils bornée ; résultats d'outils préfixés « données non fiables » ; cache par tâche (un appel identique après bascule n'est pas ré-exécuté) ; garde contre le pseudo-appel écrit en texte ; reconstitution de la réponse depuis les sources |
| `router.py` | politique Azure → local : retries bornés, `Retry-After` budgété, disjoncteur + sonde demi-ouverte, refus sans contournement, bascule persistante pour la tâche |
| `providers/foundry.py`, `providers/ollama.py` | adaptateurs ; capacités locales annoncées **après un test réel** (`probe`) |
| `tools.py` | 9 outils, droits filtrés **avant** exposition au modèle, périodes Europe/Paris → UTC calculées côté serveur, sorties bornées |
| `ui_routes.py` | table fermée de `route_id` + paramètres typés ; jamais d'URL |
| `docs.py` + `corpus/` | recherche lexicale (BM25) avec droits appliqués avant récupération ; aucune source inventée |
| `proposals.py`, `repository.py` | brouillons d'achat (A9) : empreinte, transitions, idempotence ; accès PostgreSQL |
| `security.py` | validation JWT Keycloak (JWKS) ; rôles autorisés : admin, catalog_manager, analyst, logistics, sales (les clients sont refusés) |

## Frontières de sécurité

- **Identité** : uniquement celle du jeton validé ; un modèle ne peut pas changer d'utilisateur ni de rôle. 401 sans jeton, 403 pour un client.
- **Droits** : les outils appellent la passerelle avec le jeton de l'utilisateur ; un accès refusé (403/404) est rendu au modèle comme donnée et journalisé, sans contournement.
- **Écritures** : le modèle ne peut écrire que deux choses — une ligne du journal d'actions d'interface et un brouillon `DRAFT`. Approbation et exécution sont des endpoints humains (administrateur ≠ créateur).
- **Contenu non fiable** : documents et champs texte sont des données ; l'injection « ouvre l'observabilité » est neutralisée par le serveur (route refusée selon le rôle), indépendamment de l'obéissance du modèle (test unitaire avec un modèle scripté qui obéit).
- **Secrets** : clé/identité Azure uniquement dans l'environnement du service ; jamais dans le navigateur, les journaux ou Git. Ollama n'est pas exposé hors de l'hôte.

## Protocole d'actions d'interface

`propose_ui_action` → validation (`ui_routes.validate`) → vérification d'accès à l'objet avec le jeton de l'utilisateur → ligne `ui_actions` à l'état `authorized` (clé d'idempotence ; une seule ligne en cas de rejeu) → le navigateur traduit `route_id` par sa table fermée (`Frontend/apps/admin/src/services/assistantActions.ts`, revalidation) → navigation → `POST /actions/{id}/ack` (`executed` ou `failed`). Une action n'est « exécutée » que sur cet accusé ; l'assistant ne dit jamais qu'une page est ouverte.

## Mémoire et rétention

Messages utiles et étapes factuelles seulement (aucune chaîne de pensée). Propriété par utilisateur (404 pour un autre), rétention 30 jours (purge au démarrage), suppression d'une conversation par son propriétaire. L'historique rejoué au fournisseur (12 messages + résultats d'outils déjà autorisés) permet la continuité après bascule.

## Limites connues

Pas de streaming (tâche interrogée toutes les 1,5 s) ; retrieval lexical (aucun embedding configuré, donc aucune « recherche sémantique » revendiquée) ; la conversation affichée est en mémoire de l'onglet (le serveur la conserve, mais l'interface ne la recharge pas après rechargement de page) ; garde-fous d'un petit modèle : voir `evaluation.md`.
