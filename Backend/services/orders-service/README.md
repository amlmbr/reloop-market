# orders-service : commandes, livraisons et livreurs

**Rôle** : prend les commandes des clients, coordonne la réservation du stock et le paiement (saga), suit les expéditions, les livreurs et les incidents de livraison.

| | |
|---|---|
| Technologie | Java 21, Spring Boot 4 (Maven, module du parent `Backend/services/pom.xml`) |
| Port | `8001` (réseau local ; en production d'usage, passer par la passerelle `:18081`) |
| Données | PostgreSQL, schéma `orders` (migrations Flyway `src/main/resources/db/migration`, V1 à V4) |
| Dépend de | `stock-service` (réservations), `payment-service` (paiement), `catalog-service` (références) ; Keycloak (jetons) |
| Publie | `order.created` et `order.cancelled` dans sa table `outbox_events` ; le relais (`Backend/data/outbox-relay`) les envoie à Kafka (les changements de livraison ne sont **pas** publiés sur Kafka) |

## Vue d'ensemble
| | |
|---|---|
| **Technologie** | Java 21 · Spring Boot 4 · Spring Security (JWT) · JPA/Hibernate · Flyway · Resilience4j · Micrometer |
| **Port · données** | 8001 · PostgreSQL, schéma `orders` (rôles `orders_owner` pour les migrations, `orders_svc` à l'exécution) |
| **Protocoles** | REST (OpenAPI) en entrée ; GraphQL vers le catalogue (prix et vendabilité), REST vers stock et paiement ; événements via outbox → Kafka |
| **Rôles autorisés** | `customer` (ses commandes), `admin`, `sales`, `logistics`, `analyst`, `courier` (ses missions) selon la route |

### Pourquoi Java et Spring Boot ici
Les commandes sont le **cœur transactionnel** : une commande ne doit jamais être perdue, dupliquée ni payée deux fois. Java offre des **transactions ACID** (JPA), des **migrations versionnées** (Flyway), un typage fort et des bibliothèques éprouvées pour la **résilience** (Resilience4j) et la **sécurité** (Spring Security). Le service est découpé en couches identiques partout (`controller` → `service` → `repository`, `client` pour les appels sortants).

### Méthode : une saga d'orchestration
Le service **orchestre** la saga (un seul endroit pour lire le déroulé, compensations explicites). Il n'écrit jamais le prix : il le **relit toujours au catalogue**.
```mermaid
stateDiagram-v2
    [*] --> PENDING
    PENDING --> STOCK_RESERVED: stock réservé (REST, atomique)
    PENDING --> CANCELLED: stock insuffisant
    STOCK_RESERVED --> PAYMENT_PENDING: paiement demandé
    PAYMENT_PENDING --> PAID: paiement accepté
    PAYMENT_PENDING --> PAYMENT_PENDING: résultat inconnu → réconciliation (relecture du paiement)
    PAYMENT_PENDING --> COMPENSATION_PENDING: paiement refusé
    COMPENSATION_PENDING --> PAYMENT_FAILED: stock libéré
    PAID --> PREPARING
    PREPARING --> SHIPPED: colis pris par le livreur
    SHIPPED --> DELIVERED
    PAID --> CANCELLING: annulation du client (avant la prise en charge)
    PREPARING --> CANCELLING
    CANCELLING --> CANCELLED: remboursement + stock remis
```
- **Idempotence** : `Idempotency-Key` sur `POST /v1/orders` ; une même clé renvoie la même commande.
- **Outbox** : les événements (`order.created`, …) sont écrits dans la **même transaction** puis publiés par `outbox-relay`.
- **Appels sortants résilients** : délais bornés, *bulkhead*, **disjoncteur**, reprise sûre. Une **écriture à clé d'idempotence** (paiement, remboursement) est **rejouée une seule fois** quand la connexion est coupée avant toute réponse ; **jamais** après un délai dépassé (le service a pu agir : on consulte, on ne rejoue pas). Mesures : `reloop_downstream_calls_total`, `reloop_downstream_call_seconds`, `reloop_downstream_circuit_state`.
- **Réconciliation** : une commande « paiement en cours de vérification » est relue toutes les 3 s jusqu'à son issue ; le stock reste réservé 30 minutes.

### Livraison, suivi et annulation
Ticket de livraison, affectation d'un livreur, **position simulée ou réelle** (`PUT /v1/deliveries/{id}/position`), **suivi côté client** (`GET /v1/orders/{id}/tracking` : destination au centre de la ville, position, état), e-mails « commande confirmée » et « colis pris en charge » (boîte de capture Mailpit). **Annulation avec remboursement tant que le livreur n'a pas pris le colis** (le serveur revérifie : 409 sinon) ; bouton dans « Mes commandes ».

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

## E-mails aux clients et suivi du livreur (ADR-043, 2026-12-18)
- **E-mails** : « commande confirmée » (passage à PAID) et « colis pris en charge » (prise en charge par le livreur). Écrits dans `orders.customer_emails` **dans la transaction de l'événement** (clé `(commande, type)` : un rejeu n'en crée pas un second) puis envoyés par `CustomerMailSender` (toutes les 5 s, `FOR UPDATE SKIP LOCKED`, reprise 30 s → 10 min, 8 essais). Destinataire : l'e-mail de la fiche client ; langue : préférence du compte (français par défaut) ; les commandes de démonstration n'envoient rien. Transport : **Mailpit** (`ORDERS_SMTP_HOST`, défaut `mailpit`).
- **Copie vers une vraie boîte** (démonstration, désactivée par défaut) : `ORDERS_REAL_SMTP_*` et `ORDERS_REAL_MAIL_TO`, plafonnée par `ORDERS_REAL_MAIL_MAX_PER_HOUR` (20). Activation : `scripts/configure_real_email.ps1` (mot de passe d'application saisi, jamais affiché, écrit dans `.env`).
- **Suivi sur carte** : `PUT /v1/deliveries/{id}/position` (livreur, mission en `PICKED_UP`/`IN_DELIVERY`), `GET /v1/orders/{id}/tracking` (client propriétaire ou personnel), `GET /v1/deliveries/{id}/position`. Dernière position seulement (`orders.courier_positions`), effacée à la remise du colis ; destination = centre de la ville (`CityCoordinates`).
- **Profil** : `GET/PUT /v1/customers/me` et `/preferences` (ADR-042). Un champ absent est conservé, un champ vide est effacé.
- Migrations : `V7` (préférences), `V8` (e-mails et positions), `V9` (copie vers une boîte réelle).

## Voir aussi
ADR-006 (saga, idempotence, outbox), ADR-028 et ADR-031 (livraison), ADR-026 (remises), `docs/runbooks/services.md`.

## Structure du code (JPA, ADR-040)
`com.reloop.orders` : `controller/` (5 contrôleurs minces) → `service/` (interfaces `OrderService`, `OrderSagaService`, `DeliveryService`, `CustomerService`, `OfferService`, `CartService`, `PricingService` + `…Impl`) → `repository/` (12 `JpaRepository`) → `entity/` (11 `@Entity`) ; `client/` (stock, paiement, catalogue : jeton de service, délais, corrélation, résilience) ; `mapper/`, `dto/` (33 `record`), `security/`, `exception/`.
Les écritures atomiques restent du SQL explicite dans les dépôts : saga en compare-and-set sur la version (échéances sur l'horloge de la base), transitions de livraison gardées par l'état attendu, évènements `ON CONFLICT DO NOTHING`, ticket par `INSERT … SELECT`, publication d'offres sous verrou de table. Transactions : programmatiques autour de la saga (aucune transaction ouverte pendant un appel HTTP), `@Transactional` ailleurs. Tests d'intégration sur base jetable : `Backend/services/orders-service/src/test/java/com/reloop/orders/persistence`. Détail : `docs/architecture/structure-java-jpa.md`.
