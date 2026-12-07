# Modèle de données ReLoop Market

Un seul serveur PostgreSQL, **trois schémas métier** (un par service, un rôle propriétaire et un rôle d'exécution chacun),
une **base `keycloak` séparée** gérée par Keycloak, et une base MongoDB pour le catalogue.
Le détail colonne par colonne est dans [data-dictionary.md](data-dictionary.md) (généré depuis les bases réelles).

## Distinctions voulues

| Notion | Où | Remarque |
|---|---|---|
| Référence du catalogue | MongoDB `reloop_catalog.catalog` | prix, attributs, cycle de vie ; **aucun stock** |
| Stock d'une référence par entrepôt | PostgreSQL `inventory.stock` | `(product_id, warehouse_id)` ; disponible = `on_hand − reserved` (vue dérivée) |
| Exemplaire physique | extension A2 : `inventory.units`, `quality_checks`, `unit_events` (incrément 5, ADR-010) | stock compté à la certification ; historique immuable |
| Demande de réparation | `repairs.repair_requests`, `repair_proposals`, `repair_events` (schéma `repairs`, repairs-service) | propositions expliquées ; une seule acceptée par demande |
| Client commercial | PostgreSQL `orders.customers` | peut exister sans compte de connexion |
| Compte utilisateur de connexion | **Keycloak** (base `keycloak`) | lien optionnel `orders.customers.(auth_issuer, auth_subject)` |

## Schémas relationnels (flèche = clé étrangère interne)

```mermaid
erDiagram
    CUSTOMERS ||--o{ ORDERS : passe
    ORDERS ||--|{ ORDER_ITEMS : contient
    ORDERS ||--o{ ORDER_STATUS_HISTORY : historise
    ORDERS ||--o| SAGA_INSTANCES : orchestre
    CUSTOMERS { bigint id PK
        text email UK
        text auth_issuer "nullable, avec auth_subject"
        text auth_subject "nullable, claim sub" }
    ORDERS { bigint id PK
        bigint customer_id FK
        text status
        bigint total_cents
        char3 currency }
    ORDER_ITEMS { bigint id PK
        bigint order_id FK
        int product_id "REF externe catalogue"
        int quantity
        bigint unit_price_cents }
    SAGA_INSTANCES { uuid id PK
        bigint order_id FK
        text state
        uuid reservation_id "REF externe"
        uuid payment_id "REF externe" }
```

```mermaid
erDiagram
    WAREHOUSES ||--o{ STOCK : abrite
    STOCK ||--o{ STOCK_MOVEMENTS : journalise
    STOCK ||--o{ RESERVATION_ITEMS : retenu_par
    RESERVATIONS ||--|{ RESERVATION_ITEMS : contient
    WAREHOUSES { bigint id PK
        text code UK
        int capacity_units }
    STOCK { int product_id PK "REF externe catalogue"
        bigint warehouse_id PK
        int quantity_on_hand
        int quantity_reserved }
    RESERVATIONS { uuid id PK
        bigint order_id "REF externe"
        text status
        timestamptz expires_at }
    STOCK_MOVEMENTS { bigint id PK
        timestamptz occurred_at PK "partition mensuelle"
        text movement_type
        int quantity_delta
        int reserved_delta }
```

```mermaid
erDiagram
    PAYMENTS ||--|{ PAYMENT_ATTEMPTS : tente
    PAYMENTS { uuid id PK
        bigint order_id UK "REF externe"
        bigint amount_cents
        text status
        text provider "SIMULATED" }
    PAYMENT_ATTEMPTS { uuid id PK
        uuid payment_id FK
        int attempt_no
        bool is_business_retry
        text status }
```

Chaque schéma contient aussi `idempotency_keys` et `outbox_events` (mêmes colonnes, mêmes rôles que le reste du schéma) ;
`orders` ajoute `order_status_transitions` (table de référence des transitions autorisées, appliquée par un trigger).

## Références externes (flèches pointillées : liens applicatifs)

```mermaid
flowchart LR
    subgraph PG[PostgreSQL reloop]
      OI[orders.order_items.product_id]
      ST[inventory.stock.product_id]
      RS[inventory.reservations.order_id]
      PY[payments.payments.order_id]
      SG[orders.saga_instances reservation_id / payment_id]
      CU[orders.customers auth_subject]
    end
    MG[(MongoDB catalog.product_id)]
    OD[orders.orders.id]
    KC[(Keycloak : claim sub)]
    OI -.-> MG
    ST -.-> MG
    RS -.-> OD
    PY -.-> OD
    SG -.-> RS
    SG -.-> PY
    CU -.-> KC
```

Ces liens sont **vérifiés par le code des services via leurs API** (pas de FK, pas de jointure entre services).

## Catalogue MongoDB (résumé)

`catalog` : `_id` ObjectId, `product_id` entier unique immuable (compteur atomique `counters`), `sku` unique, `name`, `category`
(`pump | electronic_board | motor | sensor | accessory`), `description`, `tags`, `price_cents`, `currency`, `status`
(`active | inactive`), `lifecycle` (`draft | published`), `attributes` (obligatoires selon la catégorie), `images`, `documents`,
`compatibility`, `published_at`, `archived_at`, `created_at`, `updated_at`, `indexed_at`, `version`.

Politique de suppression : une référence publiée ou déjà commandée est **archivée** (`status = inactive`) ;
suppression physique réservée aux brouillons jamais publiés (`published_at = null`) et jamais commandés ;
si la vérification auprès d'orders-service est impossible, la suppression est refusée.
