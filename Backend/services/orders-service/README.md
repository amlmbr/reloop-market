# orders-service : commandes, livraisons et livreurs

**Rôle** : prend les commandes des clients, coordonne la réservation du stock et le paiement (saga), suit les expéditions, les livreurs et les incidents de livraison.

| | |
|---|---|
| Technologie | Java 21, Spring Boot 4 (Maven, module du parent `Backend/services/pom.xml`) |
| Port | `8001` (réseau local ; en production d'usage, passer par la passerelle `:18081`) |
| Données | PostgreSQL, schéma `orders` (migrations Flyway `src/main/resources/db/migration`, V1 à V4) |
| Dépend de | `stock-service` (réservations), `payment-service` (paiement), `catalog-service` (références) ; Keycloak (jetons) |
| Publie | `order.created` et `order.cancelled` dans sa table `outbox_events` ; le relais (`Backend/data/outbox-relay`) les envoie à Kafka (les changements de livraison ne sont **pas** publiés sur Kafka) |

## Ce qu'il fait
- **Commandes** : `POST /v1/orders` (avec `Idempotency-Key`), consultation, devis (`/v1/orders/quote`, remises « souvent acheté avec »), transitions autorisées, annulation, contrôle et session de paiement.
- **Activité du panier** (ADR-039) : `POST /v1/carts/activity` (rôle `customer`, `Idempotency-Key`) : le front-office signale l'état du panier (références et quantités, aucun prix ; liste vide = vidé) ; le client est celui du jeton ; l'événement `cart.updated` part par l'outbox et alimente l'alerte « panier abandonné ».
- **Saga** : réserve le stock, demande le paiement, confirme ou libère ; chaque étape est reprise sans doublon grâce aux clés d'idempotence (ADR-006).
- **Livraisons et livreurs** (ADR-028, ADR-031) : machine d'états (prête, affectée, en tournée, remise, incident, retour), affectation suggérée et réaffectation, preuve de remise, rôle `courier` limité à ses propres livraisons.
- **Diagnostics** : `/v1/orders/diagnostics` pour l'exploitation.

## API principale
| Domaine | Chemins |
|---|---|
| Commandes | `/v1/orders`, `/v1/orders/{id}`, `/v1/orders/quote`, `/v1/orders/{id}/cancel`, `/v1/orders/{id}/transitions`, `/v1/orders/{id}/payment-session`, `/v1/orders/{id}/payment-check` |
| Livraisons | `/v1/deliveries`, `/v1/deliveries/{id}` et les actions `assign`, `reassign`, `unassign`, `ready`, `pickup`, `start`, `confirm`, `incident`, `return`, `return/receive`, `suggestion` |
| Livreurs | `/v1/couriers`, `/v1/couriers/me` |

Contrat complet : `Backend/contracts/openapi/reloop-api.v1.yaml`. Les droits par rôle et par action : `docs/architecture/matrice-roles-et-actions.md`.

## Sécurité
Jeton JWT Keycloak validé par `reloop-common` (signature, émetteur, expiration). Le client ne voit que ses commandes ; l'administration et la logistique voient tout ; le livreur ne voit que ses livraisons. Un bouton masqué dans l'interface ne remplace jamais ce contrôle.

## Configuration (variables, jamais de valeur secrète dans le dépôt)
`SPRING_DATASOURCE_*`, `RELOOP_SECURITY_ISSUER`, `RELOOP_SECURITY_JWKS_URI`, `RELOOP_INVENTORY_URL`, `RELOOP_PAYMENT_URL`, `RELOOP_CATALOG_URL`, `RELOOP_TOKEN_URL`, `RELOOP_ORDERS_CLIENT_SECRET`, `RELOOP_SIMULATION_ENABLED`. Modèle : `.env.example` (généré depuis `docker-compose.yml`).

## Lancer et tester
```bash
docker compose --profile core up -d --build orders-service        # service seul (avec ses dépendances)
python scripts/maven_test.py orders-service                        # tests Java, dans Docker (JDK 21)
.venv/Scripts/python -m pytest tests/integration/services -q -p no:cacheprovider    # pile réelle
```

## Voir aussi
ADR-006 (saga, idempotence, outbox), ADR-028 et ADR-031 (livraison), ADR-026 (remises), `docs/runbooks/services.md`.

## Structure du code (JPA, ADR-040)
`com.reloop.orders` : `controller/` (5 contrôleurs minces) → `service/` (interfaces `OrderService`, `OrderSagaService`, `DeliveryService`, `CustomerService`, `OfferService`, `CartService`, `PricingService` + `…Impl`) → `repository/` (12 `JpaRepository`) → `entity/` (11 `@Entity`) ; `client/` (stock, paiement, catalogue : jeton de service, délais, corrélation, résilience) ; `mapper/`, `dto/` (33 `record`), `security/`, `exception/`.
Les écritures atomiques restent du SQL explicite dans les dépôts : saga en compare-and-set sur la version (échéances sur l'horloge de la base), transitions de livraison gardées par l'état attendu, évènements `ON CONFLICT DO NOTHING`, ticket par `INSERT … SELECT`, publication d'offres sous verrou de table. Transactions : programmatiques autour de la saga (aucune transaction ouverte pendant un appel HTTP), `@Transactional` ailleurs. Tests d'intégration sur base jetable : `Backend/services/orders-service/src/test/java/com/reloop/orders/persistence`. Détail : `docs/architecture/structure-java-jpa.md`.
