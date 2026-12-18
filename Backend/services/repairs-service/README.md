# repairs-service : réparations, correspondance de pièces et recommandations

**Rôle** : gère les **demandes de réparation** d'un équipement, trouve automatiquement les pièces compatibles disponibles, et propose des recommandations d'achat et de prévision.

| | |
|---|---|
| Technologie | Python, FastAPI |
| Port | `8006` |
| Données | PostgreSQL, schéma `repairs` (migrations V1 à V3 : besoins par pièce, quantité, urgence, échéance, plusieurs pièces) |
| Dépend de | `catalog-service` (références, GraphQL), `stock-service` (disponibilité et réservations, gRPC et REST), `orders-service`, Keycloak |
| Publie | événements `repair.*` (outbox, puis Kafka) |

## Vue d'ensemble
| | |
|---|---|
| **Technologie** | Python 3.12 · FastAPI · psycopg · Alembic · **gRPC client** (stock) · SMTP (e-mail au réparateur) |
| **Port · données** | 8006 · PostgreSQL, schéma `repairs` (demandes, propositions, historique append-only, **réparateurs**, **interventions**) |
| **Protocoles** | REST ; gRPC vers `stock-service` (lecture groupée des exemplaires certifiés) |

### Pourquoi ce choix
Le service est riche en **règles de calcul explicables** (rapprochement, recommandations, plan d'achats, prévision) : Python et Pydantic permettent de les écrire, les tester et les expliquer vite. La lecture des exemplaires passe par **gRPC** (un appel pour 100 produits).

### Méthode : de la demande à l'intervention
```mermaid
sequenceDiagram
    participant C as Client (boutique)
    participant R as repairs-service
    participant S as stock-service
    participant P as Personnel (commercial)
    participant T as Réparateur partenaire
    C->>R: demande (secteur, catégorie, symptôme)
    R->>S: exemplaires certifiés compatibles (gRPC)
    R-->>C: propositions de pièces EXPLIQUÉES (rien n'est réservé sans accord)
    P->>R: suggestions de réparateurs (secteur, catégorie, disponibilité, charge)
    P->>R: « Contacter » un réparateur
    R-->>T: e-mail (boîte de capture)
    P->>R: acceptée → en cours → terminée
    R-->>C: avancement visible ; coordonnées après acceptation
```
- **Rapprochement expliqué** : score décomposé (compatibilité validée, catégorie, grade…), raisons d'exclusion ; recherche relancée automatiquement quand une pièce devient disponible.
- **Réparateurs partenaires (ADR-044)** : annuaire par **secteur** et **catégorie**, disponibilité (`AVAILABLE`, `LIMITED`, `UNAVAILABLE`), charge maximale ; suggestions **classées et expliquées** ; un seul réparateur actif par dossier ; transitions contrôlées (`CONTACTED → ACCEPTED → IN_PROGRESS → COMPLETED`, ou refus/annulation qui libère le dossier) ; le client ne voit ni e-mail ni note interne, et les coordonnées seulement après acceptation. API sans `POST` (création par `PUT` avec identifiant choisi : rejouable sans doublon).
- **Équipements par secteur** : `GET /v1/repairs/equipment-models` renvoie, pour chaque modèle, les **secteurs** de ses références compatibles (la boutique filtre automobile, aéronautique, industrie…, avec saisie libre pour un équipement absent de la liste).
- **Résilience** : les lectures gRPC vers le stock sont **rejouées une fois** (nouvelle échéance) après un délai dépassé ou une indisponibilité ; mesures `repairs_downstream_calls_total`.
- **Recommandations** : modèle appris sur des paniers simulés (« souvent acheté avec »), plan d'achats sous budget, prévision de la demande.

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
