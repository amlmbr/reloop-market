# Architecture — assistants phase 2 (client, personnel, réceptions, automatisations, routeur)

Complète [structure-des-dossiers](structure-des-dossiers.md) et [ADR-011](../adr/ADR-011-assistant-et-recommandations.md). Décisions : ADR-016 à ADR-019.

```mermaid
flowchart LR
  subgraph Front
    C[Boutique client\nAssistantPanel] -->|/v1/customer-assistant/*| G
    A[Back-office\nAssistant · Rapports · Réceptions] -->|/v1/assistant/*| G
  end
  G[NGINX passerelle\nJWT Keycloak] --> S
  subgraph S[assistant-service]
    CA[Agent client\nrègles + outils client] --> R
    SA[Agent personnel\nrègles + outils internes] --> R
    SA --> REP[reporting + exports\ncalcul déterministe]
    SA --> RCP[receipts\nextraction → validation → exécution]
    AUT[automations\nfenêtres idempotentes]
    R[Routeur LLM\nAzure · Azure 2 · OpenRouter · local\npolitique de données · disjoncteurs · journal]
    CTX[contexte à budget\ncache de réponses documentaires]
  end
  S -->|jeton de l'utilisateur| G2[API métier\ncommandes · stock · catalogue · réparations]
  AUT -.->|identité de service\nNOT_CONFIGURED par défaut| G2
  S --> PG[(PostgreSQL schéma assistant)]
  R --> M1[Azure Foundry*] & M2[OpenRouter*] & M3[Ollama local]
```
\* `NOT_CONFIGURED` tant qu'aucun accès n'est fourni.

## Frontières
| Élément | Règle |
|---|---|
| Identité | toujours le jeton validé ; jamais un identifiant fourni par le client ou le modèle |
| Écritures métier | uniquement via les API des services, avec le jeton de l'utilisateur, une clé d'idempotence stable et une vérification avant rejeu |
| Calcul | code déterministe ; le modèle reformule |
| Données vers un modèle | classe `internal` (personnel) ou `personal` (client) ; un fournisseur ne reçoit que les classes que sa politique admet (OpenRouter : `public` seulement par défaut) |
| Cache | réponses documentaires seulement, isolées par utilisateur, public, droits, version du corpus, politique et fournisseur ; jamais un prix, un stock, une action |

## Tables ajoutées (migrations V2 et V3)
`reports`, `report_files`, `receipt_policy`, `receipt_batches`, `receipt_lines`, `automation_runs`, `provider_calls`, `user_preferences` ; colonnes `audience`, `correlation_id`, compteurs de tâche (`step_count`, `tokens_*`, `resume_count`, `limits`) ; états de tâche `awaiting_approval`, `partial`, `interrupted`.

## États d'une tâche
`queued → running → done | partial | failed | cancelled` ; `interrupted` au redémarrage du service, reprise explicite sous le même identifiant (mêmes clés d'idempotence : aucune écriture doublée). `partial` : limite de jetons ou de coût atteinte, ou réponse tronquée — dite, jamais présentée comme complète.
