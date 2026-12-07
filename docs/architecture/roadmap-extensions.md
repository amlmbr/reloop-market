# Feuille de route des extensions absentes (MCP, compléments)

> État constaté le **2026-11-20** (gRPC retiré de cette liste le 2026-12-07 : implémenté et vérifié, voir [ADR-021](../adr/ADR-021-grpc-inventaire.md)). Rien de ce qui suit n'est implémenté : ce sont des propositions et des conditions d'acceptation.

| Extension | Statut | Contrat | Pourquoi pas maintenant |
|---|---|---|---|
| MCP (outils de l'assistant exposés par un serveur MCP) | **Absent** | Décrit ci-dessous | Les outils sont des fonctions internes typées ; aucun besoin d'un second processus tant que l'assistant ne tourne que dans `assistant-service` |
| Fournisseur cloud (Azure / Foundry) | **Écrit, jamais exécuté** | `assistant-service/app/clients/providers/foundry.py` | aucun abonnement ni déploiement fourni (voir `docs/innovations/A6-assistant-interne/`) |
| Événements de navigation, A7, A10 | Non développés | fiches `docs/innovations/A7-…`, `A10-…` | décisions assumées, voir les fiches |

## MCP : conception proposée

- Le **client MCP** serait hébergé par `assistant-service` ; un **serveur MCP** dédié (un second processus du même conteneur ou un petit service) exposerait les outils actuels du registre (`list_repairs`, `get_repair`, `list_orders`, `get_inventory`, `search_parts`, `get_purchase_plan`, `get_repair_procurement`, `search_authorized_documents`, `prepare_purchase_proposal`, `propose_ui_action`).
- Règles inchangées : chaque outil appelle l'API par la gateway **avec le jeton de l'utilisateur** ; les sorties restent bornées, datées et traitées comme des données non fiables ; les outils exposés au modèle sont filtrés par les rôles avant l'appel.
- Traçabilité attendue : l'appel au modèle et l'appel à l'outil identifiables dans les traces OpenTelemetry (deux spans distincts, même identifiant de corrélation).
- Condition d'acceptation : les 10 cas de `scripts/eval_assistant.py` (9 conformes à ce jour) ne doivent pas régresser avec MCP, et un test doit prouver qu'un outil refusé par l'API (403/404) reste refusé via MCP.

## Ce qui existe aujourd'hui à la place

| Besoin | Implémentation actuelle | Où |
|---|---|---|
| Outils métier appelables par l'assistant | registre interne de fonctions typées, arguments validés par schéma strict, exécutées avec le jeton de l'utilisateur | `Backend/innovations/assistant-service/app/services/tools.py` |
| Routes d'interface renvoyées par le chat | catalogue de routes validé par rôle ; l'action est un enregistrement (`ui_actions`) accusé par le client | `app/services/ui_routes.py`, `GET /v1/assistant/ui-routes` |
| Disponibilité du stock pour les réparations | REST | `repairs-service/app/clients/neighbours.py` |
