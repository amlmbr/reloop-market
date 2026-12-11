# catalog-service : catalogue des références (GraphQL)

**Rôle** : propriétaire des **références** (fiches produit : nom, prix, descripteurs, statut, compatibilités). Il ne stocke **jamais** les quantités : il les lit auprès de `stock-service` (gRPC).

| | |
|---|---|
| Technologie | Python, FastAPI, Strawberry GraphQL |
| Port | `8004` ; via la passerelle : `/v1/catalog/graphql` |
| Données | MongoDB (références, versions) ; quantités : `stock-service` en gRPC (TLS mutuel) |
| Dépend de | MongoDB, `stock-service`, Keycloak (jetons) |

## Ce qu'il fait
- **Lecture** (tout utilisateur connecté : administration, gestionnaire de catalogue, analyse, logistique, ventes, client, compte de service) : liste filtrée et paginée (`products`), fiche (`product`), lecture par identifiants (`productsByIds`), avec disponibilité.
- **Gestion** (rôles `catalog_manager` et `admin` seulement) : `createProduct`, `updateProduct` (**version optimiste** : une modification sur une fiche périmée est refusée ; le statut de la fiche est un champ de la modification), `archiveProduct`, `deleteDraftProduct` (seul un brouillon se supprime ; un produit publié ne peut qu'être archivé, l'historique des commandes est préservé).
- **DataLoader** (ADR-023) : regroupe les lectures de stock, pas de requête par produit.
- GraphiQL (IDE GraphQL) disponible en développement seulement.

## Sécurité
Chaque opération GraphQL exige un jeton valide **et** le bon rôle, vérifié côté serveur (`app/graphql/permissions.py`, refus journalisé). Le prix, l'identifiant et le statut ne sont jamais déduits de l'interface.

## Configuration
`CATALOG_ISSUER`, `CATALOG_JWKS_URL`, `CATALOG_MONGO_HOST`, `CATALOG_MONGO_PORT`, `CATALOG_MONGO_USER`, `CATALOG_MONGO_PASSWORD`, `CATALOG_STOCK_GRPC_TARGET`, `CATALOG_STOCK_GRPC_CA`, `CATALOG_STOCK_GRPC_CERT`, `CATALOG_STOCK_GRPC_KEY`.

## Santé et mesures
`GET /health/live`, `GET /health/ready` (vérifie MongoDB), `GET /metrics` (Prometheus).

## Lancer et tester
```bash
docker compose --profile core up -d --build catalog-service
cd Backend/services/catalog-service && ../../../.venv/Scripts/python -m pytest tests -q      # tests unitaires
.venv/Scripts/python -m pytest tests/integration/services -q -p no:cacheprovider              # pile réelle
```

## Voir aussi
ADR-002 (MongoDB pour le catalogue), ADR-014 (descripteurs), ADR-023 (GraphQL, DataLoader).
