# ADR-011 — Assistant interne (A6/A9), recommandations (A4) : découpage en services

**Statut** : acceptée — implémentée et vérifiée (hors Azure, jamais exécuté) — **Exigences** : innovations A4, A5, A6, A9 (`docs/innovations/`).

## Contexte
Il faut un assistant en langage naturel (Azure Foundry en principe, Llama local en secours), des actions d'interface, des brouillons d'achat approuvables et des recommandations de pièces, sans fragiliser le socle (Keycloak, passerelle, services Java/FastAPI) ni le design responsive.

## Décisions
| Sujet | Décision | Raison |
|---|---|---|
| Assistant | **Nouveau service** `assistant-service` (FastAPI, schéma PostgreSQL `assistant`, rôles `assistant_owner`/`assistant_svc`) | cycle de vie, secrets (Azure) et dépendances (Ollama/Azure) propres ; ne doit pas élargir la surface des services métier |
| Identité de l'assistant | Il **rejoue le jeton Keycloak de l'utilisateur** vers la passerelle ; aucun compte technique | les droits et le 404 objet restent ceux de l'utilisateur ; un modèle ne peut pas obtenir plus que lui |
| Identité Azure | Distincte (Entra / clé en dernier recours), **jamais** le jeton Keycloak | un JWT Keycloak n'est pas un jeton Azure |
| Appels d'outils | **Exécutés par notre backend** (function calling), registre fermé de 9 outils, arguments validés | Foundry ne joint pas `localhost` ; aucun outil SQL/admin/écriture libre |
| Latence | Chat **asynchrone** : `POST` → 202 + tâche interrogée ; pas de streaming | la passerelle coupe à 10 s, le démarrage à froid du modèle local dépasse 1 minute |
| Basculement | Routeur : retries bornés, `Retry-After` budgété, disjoncteur + sonde demi-ouverte ; **401/403/filtre de contenu = pas de bascule** ; une fois basculée, la tâche reste locale | éviter d'utiliser le local pour contourner un refus ; éviter l'aller-retour en pleine tâche |
| Actions d'interface | Registre fermé de `route_id` (jamais d'URL), ledger persistant (proposed → authorized → executed/failed), **accusé** de l'interface, revalidation côté interface | un modèle propose, le serveur autorise, l'interface confirme |
| Achats (A9) | Brouillons dans `assistant` ; approbation liée à **version + empreinte** ; créateur ≠ approbateur ; exécution simulée idempotente | aucune écriture sans approbation humaine ; aucun fournisseur réel |
| Recommandations (A4) | **Dans `repairs-service`** (pas de service séparé) | mêmes données et droits ; un service dédié se justifierait avec une V2 entraînée |
| A5 multi-pièces | Dans `repairs-service` : colonne `additional_categories` (migration V2, contraintes SQL), `plan_purchases_multipart` (`?parts=multi`, défaut inchangé) | la correspondance, la réservation et les brouillons A9 restent « une pièce par dossier » (extension ultérieure) ; opt-in pour ne pas modifier le contrat existant |
| A7, A10 | **Non développés** | pas de moteur d'extraction ni de données réelles ; fine-tuning non justifié par les mesures |

## Conséquences
- La passerelle expose `/v1/assistant/**` et `/v1/recommendations` ; CORS autorise `PATCH` (retrait de lignes d'un brouillon).
- L'état « Azure prêt » n'existe qu'après un appel réussi (`scripts/foundry_smoke.py`) ; sinon `NOT_CONFIGURED` / `UNVERIFIED`.
- Risques assumés : petit modèle local imparfait (garde-fous : réponse en pseudo-appel écartée, reconstitution depuis les sources) ; retrieval lexical seulement.
