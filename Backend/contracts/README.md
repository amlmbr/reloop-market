# Backend/contracts/ : contrats d'abord (contract-first)

| Fichier | Contrat | Vérifié par |
|---|---|---|
| `openapi/reloop-api.v1.yaml` | API REST versionnée `/v1` : opérations, schémas, sécurité OIDC, rôles (`x-roles`) | `tests/contract` + tests d'intégration de conformité |
| `graphql/catalog.graphql` | API GraphQL du catalogue (CRUD) | tests d'authentification et de catalogue ; **dérive** entre ce SDL et le schéma exporté par Strawberry : `catalog-service/tests/unit/test_validation_and_contract.py` (dans les deux sens) |
| `proto/inventory/v1/inventory.proto` | gRPC interne : lecture groupée des exemplaires et de la disponibilité | `tests/integration/repairs/test_grpc_inventory.py` |
| `events/envelope.v1.json` | enveloppe et types d'événements métier (aucune donnée personnelle) | validation dans le relais et dans Spark (quarantaine) |

Les types TypeScript (`Frontend/packages/shared-types`) sont générés depuis l'OpenAPI : `npm run gen:types`. Toute route a ses rôles déclarés.
