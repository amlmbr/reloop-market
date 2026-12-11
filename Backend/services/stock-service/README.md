# stock-service : entrepôts, stock, réservations et exemplaires

**Rôle** : propriétaire des **quantités** (jamais dupliquées ailleurs) : entrepôts, niveaux de stock, réservations, mouvements et traçabilité des exemplaires de pièces.

| | |
|---|---|
| Technologie | Java 21, Spring Boot 4 ; serveur gRPC (TLS mutuel) en plus de l'API REST |
| Ports | REST `8002` ; gRPC interne (certificats : volumes `grpc-*`) |
| Données | PostgreSQL, schéma `inventory` (V1 stock, V2 exemplaires, V3 index du flux de mouvements, V4 plusieurs exemplaires par réparation) ; vue `inventory.warehouse_occupancy` |
| Dépend de | Keycloak (jetons) ; appelé par `orders-service`, `repairs-service`, `catalog-service` (gRPC) |
| Publie | `stock.movement` (outbox, puis Kafka) |

## Ce qu'il fait
- **Stock** : consultation, ajout, correction ; chaque changement crée un **mouvement** daté (réception, sortie, réservation).
- **Réservations** : réserver, confirmer, consommer, libérer (`/v1/inventory/reservations/...`) ; disponibilité (`/v1/availability`).
- **Entrepôts** : `/v1/warehouses` avec capacité et taux d'occupation.
- **Exemplaires** (`/v1/inventory/units`) : réserver, installer, libérer, contrôles qualité (traçabilité d'une pièce de réemploi).
- **Saturation** (ADR-036) : chaque événement `stock.movement` porte `warehouse_capacity_units` et `warehouse_used_units` **après** le mouvement, dans la même transaction. Saturé = strictement au-dessus de 90 %.
- **gRPC** (ADR-021) : lecture de disponibilité et flux de mouvements par paquets, pour `catalog-service` et `repairs-service`.

## Sécurité
JWT Keycloak ; les droits par rôle et par action sont dans `docs/architecture/matrice-roles-et-actions.md` (contrôlés côté serveur).

## Configuration
`SPRING_DATASOURCE_*`, `RELOOP_SECURITY_ISSUER`, `RELOOP_SECURITY_JWKS_URI`, `RELOOP_GRPC_TLS_CERT`, `RELOOP_GRPC_TLS_KEY`, `RELOOP_GRPC_TLS_CLIENT_CA`, `RELOOP_GRPC_TLS_CRL`.

## Lancer et tester
```bash
docker compose --profile core up -d --build stock-service
python scripts/maven_test.py stock-service
.venv/Scripts/python -m pytest tests/integration/services -q -p no:cacheprovider
```

## Voir aussi
ADR-017 (réceptions), ADR-021 (gRPC), ADR-036 (saturation), `docs/runbooks/services.md`.
