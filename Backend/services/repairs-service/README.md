# repairs-service : réparations, correspondance de pièces et recommandations

**Rôle** : gère les **demandes de réparation** d'un équipement, trouve automatiquement les pièces compatibles disponibles, et propose des recommandations d'achat et de prévision.

| | |
|---|---|
| Technologie | Python, FastAPI |
| Port | `8006` |
| Données | PostgreSQL, schéma `repairs` (migrations V1 à V3 : besoins par pièce, quantité, urgence, échéance, plusieurs pièces) |
| Dépend de | `catalog-service` (références, GraphQL), `stock-service` (disponibilité et réservations, gRPC et REST), `orders-service`, Keycloak |
| Publie | événements `repair.*` (outbox, puis Kafka) |

## Ce qu'il fait
- **Demandes de réparation** : `POST /v1/repairs` avec un **besoin par pièce** (catégorie, quantité, urgence, échéance, plusieurs pièces possibles) ; consultation, annulation, clôture.
- **Correspondance automatique** : `POST /v1/repairs/{id}/match` cherche, **pièce par pièce**, les références compatibles disponibles et crée des propositions ; elles sont ensuite **acceptées ou refusées** (`/proposals/{id}/accept` et `/reject`) ; l'acceptation réserve le stock. Aucune compatibilité n'est inventée : la liste vient du catalogue.
- **Modèles d'équipement** : `/v1/repairs/equipment-models`.
- **Recommandations** : « souvent acheté avec » (`/v1/recommendations`, `/v1/recommendations/basket`, modèle item2vec sur paniers simulés, à peine meilleur qu'un simple comptage), plan d'achats A5 (`/v1/repairs/recommendations/purchases`) et prévision de la demande A8 (`/v1/repairs/recommendations/forecast`).

## Sécurité
Jeton Keycloak ; les droits par rôle et par action sont dans `docs/architecture/matrice-roles-et-actions.md` et sont contrôlés côté serveur (un client ne voit que ses propres demandes).

## Configuration
`REPAIRS_PG_*`, `REPAIRS_ISSUER`, `REPAIRS_JWKS_URL`, `REPAIRS_TOKEN_URL`, `REPAIRS_CLIENT_SECRET`, `REPAIRS_CATALOG_URL`, `REPAIRS_INVENTORY_URL`, `REPAIRS_INVENTORY_GRPC_*`, `REPAIRS_ORDERS_URL`.

## Santé et mesures
`GET /health/live`, `GET /health/ready`, `GET /metrics`.

## Lancer et tester
```bash
docker compose --profile core up -d --build repairs-service
cd Backend/services/repairs-service && ../../../.venv/Scripts/python -m pytest tests/unit -q
.venv/Scripts/python -m pytest tests/integration/repairs -q -p no:cacheprovider     # pile réelle
```

## Voir aussi
ADR-010 (réparations et traçabilité des unités), ADR-026 (recommandation et remises), ADR-032 (besoin de réparation et couverture par pièce), `docs/runbooks/repairs.md`.
