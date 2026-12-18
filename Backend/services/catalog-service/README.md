# catalog-service : catalogue des références (GraphQL)

**Rôle** : propriétaire des **références** (fiches produit : nom, prix, descripteurs, statut, compatibilités). Il ne stocke **jamais** les quantités : il les lit auprès de `stock-service` (gRPC).

| | |
|---|---|
| Technologie | Python, FastAPI, Strawberry GraphQL |
| Port | `8004` ; via la passerelle : `/v1/catalog/graphql` |
| Données | MongoDB (références, versions) ; quantités : `stock-service` en gRPC (TLS mutuel) |
| Dépend de | MongoDB, `stock-service`, Keycloak (jetons) |

## Vue d'ensemble
| | |
|---|---|
| **Technologie** | Python 3.12 · FastAPI · **Strawberry GraphQL** · MongoDB (Motor) · MinIO (photos) |
| **Port · données** | 8004 · MongoDB `reloop_catalog` (références) ; MinIO bucket `product-images` |
| **Protocoles** | **GraphQL** (lecture et gestion) · REST pour le catalogue **public** sans connexion, les photos et les référentiels · **gRPC client** vers le stock (disponibilités) |

### Pourquoi GraphQL et MongoDB
Une pompe, un calculateur avionique et un moteur n'ont **pas les mêmes attributs** : MongoDB stocke des **documents à schéma variable**, validés par catégorie. GraphQL permet à chaque écran de demander **exactement** les champs voulus (carte produit, fiche, tableau d'administration) et de charger **en une requête** la disponibilité (via un *DataLoader* qui regroupe les appels gRPC vers le stock), les compatibilités et les photos.

### Méthode
- **Le catalogue ne stocke jamais les quantités** : il les lit chez `stock-service`.
- **Cycle de vie** : brouillon → publié ; **archivage** (`archiveProduct`, l'historique de commandes est conservé) et **restauration** (`restoreProduct`, le produit redevient actif, donc visible s'il est publié ; rôles `admin` et `catalog_manager`).
- **Référentiels paramétrables** (secteurs, catégories, natures) : automobile, aéronautique, industrie, **ferroviaire, maritime**, agriculture, construction, électroménager… ajoutés sans redéploiement.
- **Versions optimistes** : une modification sur une version obsolète est refusée (conflit) au lieu d'écraser les changements d'un collègue.

## Ce qu'il fait
- **Lecture** (tout utilisateur connecté : administration, gestionnaire de catalogue, analyse, logistique, ventes, client, compte de service) : liste filtrée et paginée (`products`), fiche (`product`), lecture par identifiants (`productsByIds`), avec disponibilité.
- **Gestion** (rôles `catalog_manager` et `admin` seulement) : `createProduct`, `updateProduct` (**version optimiste** : une modification sur une fiche périmée est refusée ; le statut de la fiche est un champ de la modification), `archiveProduct`, `deleteDraftProduct` (seul un brouillon se supprime ; un produit publié ne peut qu'être archivé, l'historique des commandes est préservé).
- **DataLoader** (ADR-023) : regroupe les lectures de stock, pas de requête par produit.
- GraphiQL (IDE GraphQL) disponible en développement seulement.

## Photographies de produits (ADR-038)
- `POST /v1/catalog/products/{id}/images` : envoi multipart (rôles `admin`, `catalog_manager`) ; fichier JPEG, PNG ou WebP de 5 Mo au plus, **réencodé en JPEG** (EXIF et GPS supprimés), provenance obligatoire (`representation`, `alt`, `credit`, `license`). **Idempotent** : la même photo envoyée deux fois n'existe qu'une fois.
- `DELETE /v1/catalog/products/{id}/images/{image_id}` : retrait d'une photographie envoyée (fichier et référence).
- `GET`/`HEAD /v1/catalog/images/{image_id}.jpg` : lecture **publique** (la seule route publique hors connexion, exception documentée dans l'ADR-038).
- Stockage : compartiment MinIO `product-images` (compte `catalog_images`), jamais les zones du lac. Sans MinIO (profil `data` absent), l'envoi répond `503 image_storage_unavailable` ; créer un produit sans image fonctionne toujours.

## Sécurité
Chaque opération GraphQL exige un jeton valide **et** le bon rôle, vérifié côté serveur (`app/graphql/permissions.py`, refus journalisé). Le prix, l'identifiant et le statut ne sont jamais déduits de l'interface.

## Configuration
`CATALOG_ISSUER`, `CATALOG_JWKS_URL`, `CATALOG_MONGO_HOST`, `CATALOG_MONGO_PORT`, `CATALOG_MONGO_USER`, `CATALOG_MONGO_PASSWORD`, `CATALOG_MINIO_ENDPOINT`, `CATALOG_MINIO_ACCESS_KEY`, `CATALOG_MINIO_SECRET_KEY` (photographies), `CATALOG_STOCK_GRPC_TARGET`, `CATALOG_STOCK_GRPC_CA`, `CATALOG_STOCK_GRPC_CERT`, `CATALOG_STOCK_GRPC_KEY`.

## Santé et mesures
`GET /health/live`, `GET /health/ready` (vérifie MongoDB), `GET /metrics` (Prometheus).

## Lancer et tester
```bash
docker compose --profile core up -d --build catalog-service
cd Backend/services/catalog-service && ../../../.venv/Scripts/python -m pytest tests -q      # tests unitaires
.venv/Scripts/python -m pytest tests/integration/services -q -p no:cacheprovider              # pile réelle
```

## Catalogue public (ADR-041)
`GET /v1/catalog/public/products`, `/products/{id}`, `/referentials` : sans jeton, lecture seule, **références publiées et actives seulement**, projection explicite des champs (ni brouillon, ni donnée interne, ni disponibilité). Limite par adresse IP à la passerelle. Code : `app/routers/public.py`.

## Voir aussi
ADR-002 (MongoDB pour le catalogue), ADR-014 (descripteurs), ADR-023 (GraphQL, DataLoader), ADR-038 (photographies, compartiment MinIO séparé).
