# Services Java : architecture en couches, JPA et Lombok (ADR-040)

Ce document décrit l'état **réel** du code après la migration (révision de départ `2e932b3`, branche `structure-backend-frontend-android`). Il complète [structure-des-dossiers.md](structure-des-dossiers.md) et l'[ADR-040](../adr/ADR-040-couches-jpa-et-lombok.md). Preuves et résultats exacts : [`docs/evidence/migration-jpa-20261215/README.md`](../evidence/migration-jpa-20261215/README.md).

## 1. Inventaire avant migration (2e932b3)

| Module | Rôle | Routes | Accès aux données | Schéma / rôle |
|---|---|---|---|---|
| `reloop-common` (bibliothèque) | erreurs Problem, corrélation, sécurité JWT, **idempotence**, **outbox** | — | `JdbcClient` (2 classes) | tables `idempotency_keys` et `outbox_events` de **chaque** schéma |
| `stock-service` | stock, entrepôts, réservations atomiques, exemplaires traçables (A2), serveur gRPC | `/v1/warehouses`, `/availability`, `/inventory`, `/inventory/movements`, `/inventory/reservations[/{id}[/confirm|release|consume]]`, `/inventory/units[/{id}[/quality-checks|reserve|release|install]]` ; gRPC `InventoryAvailability` (3 méthodes) | `JdbcClient` : 3 dépôts (stock, réservations, exemplaires) | schéma `inventory`, rôle d'exécution `inventory_svc` (propriétaire `inventory_owner`) |
| `payment-service` | paiement simulé ou Stripe en **mode test**, remboursement, webhook signé | `/v1/payments[/{id}[/refund|checkout-session]]`, `/webhooks/stripe` | `JdbcClient` : 1 dépôt | schéma `payments`, rôle `payments_svc` |
| `orders-service` | commandes, **saga** (réserver, payer, compenser), annulation, **livraisons et livreurs**, offres « acheté avec », panier, clients | `/v1/orders…`, `/v1/customers`, `/v1/deliveries…`, `/v1/couriers…`, `/v1/offers…`, `/v1/carts/activity`, `/v1/diagnostics` | `JdbcClient` : 7 dépôts | schéma `orders`, rôle `orders_svc` |

Privilèges (bootstrap `01-roles-and-schemas.sql` + `02-post-migrate-grants.sql`) : `*_svc` = `SELECT, INSERT, UPDATE` sur les tables (+ séquences) ; `DELETE` seulement sur `idempotency_keys` et `outbox_events` ; **ni UPDATE ni DELETE** sur `inventory.quality_checks` et `inventory.unit_events` (historiques append-only). Aucun service n'utilise le superutilisateur.

Migrations : Flyway par service (`orders` V1–V4, `inventory` V1–V4, `payments` V1–V3), appliquées par les jobs Compose `flyway-*` avec le rôle propriétaire ; les services démarrent avec `flyway.enabled: false`. **Inchangé.**

Appels entre services : orders → stock (REST : réserver, confirmer, libérer, consommer), orders → payment (REST : payer, rembourser, consulter, page de paiement), orders → catalog (GraphQL, lecture produit), repairs-service → stock (gRPC, hors périmètre Java : serveur côté stock). Résilience : `ResilientHttpClient` (délais, bulkhead, circuit breaker, nouvelles tentatives seulement si sûr) — **non modifiée**. Outbox : `outbox_events` écrite dans la transaction métier, publiée vers Kafka par `Backend/data/outbox-relay` (Python, lit avec le rôle `*_svc` de chaque service) — **contrat inchangé** (mêmes colonnes, enveloppe `envelope.v1.json`).

Hors périmètre de la migration (rôles inchangés) : NGINX + `gateway-auth-service` (passerelle et validateur JWT), Keycloak, `auth-service`, services Python (`catalog-service` + Strawberry GraphQL, `insights-service`, `repairs-service`, `assistant-service`), MongoDB.

Composants inactifs ou partagés : `reloop-common` est une **bibliothèque** (pas un service) ; `Backend/data/flink-alerts` est un module Maven autonome (Java 17, hors parent Spring) non concerné.

## 2. Arborescence réelle après migration

**Totaux réels (comptés dans le code, vérifiables par `grep -rl "^@Entity"` et `grep -rl "extends JpaRepository"`) : 24 entités et 24 `JpaRepository`** — reloop-common 2 / 2, payment-service 2 / 1, stock-service 9 / 9, orders-service 11 / 12 (le dépôt `DeliveryRepository` est un second dépôt sur l'entité `Shipment`). Les classes de clé composite (`IdempotencyKeyId`, `StockLevelId`, `CrossSellOfferId`, `ShipmentLineId`) et les interfaces de projection (`ReservationHead`, `SagaView`, `ShipmentSummary`) ne sont comptées ni comme entités ni comme dépôts.

```
Backend/services/
  pom.xml                       parent : Spring Boot 4.1.2, Lombok (provided), processeur d'annotations déclaré
  reloop-common/…/com/reloop/common/
    config/      CorrelationFilter
    dto/         Link, Linked                        (HATEOAS)
    entity/      OutboxEvent, IdempotencyKey(+Id)    (tables présentes dans chaque schéma)
    repository/  OutboxEventRepository, IdempotencyKeyRepository
    event/       OutboxWriter                        (écrit l'outbox dans la transaction de l'appelant)
    service/     IdempotencyService
    exception/   ApiException, GlobalExceptionHandler, Problems
    security/    SecurityConfig, ProblemAuthHandlers, …
  stock-service/…/com/reloop/stock/
    controller/  InventoryController, UnitController
    dto/         22 Request/Response
    service/     InventoryService(+Impl), UnitService(+Impl), StockMovementRecorder, ReservationSweeper
    repository/  9 JpaRepository : StockLevel, StockAvailability (vue), WarehouseOccupancy (vue), StockMovement, Reservation, ReservationItem, Unit, QualityCheck, UnitEvent (+ la projection ReservationHead, qui n'est pas un dépôt)
    entity/      9 entités (dont 2 vues en lecture seule) + la clé de stock
    mapper/      StockMapper, ReservationMapper, UnitMapper
    grpc/        GrpcServer, InventoryGrpcService, GrpcAuthInterceptor, GrpcRevocationInterceptor   (point d'entrée gRPC = « contrôleur » ; instrumentation a2b230d conservée)
    security/    RouteRules       config/ ReservationProperties
  payment-service/…/com/reloop/payment/
    controller/  PaymentController
    dto/         5            service/ PaymentService(+Impl)
    client/      StripeGateway, StripeEvents      security/ StripeSignature, RouteRules
    repository/  PaymentRepository     entity/ Payment, PaymentAttempt     mapper/ PaymentMapper     config/ PaymentProperties
  orders-service/…/com/reloop/orders/
    controller/  OrderController, DeliveryController, CustomerController, OfferController, CartController
    dto/         33 Request/Response
    service/     OrderService, OrderSagaService, DeliveryService, CustomerService, OfferService, CartService, PricingService (chacun + Impl)
                 + logique pure : DeliveryStateMachine, OfferPricing, ShipmentTracking, CourierSuggestion, TicketNumbers, SagaState ; SagaReconciler (planifié)
    client/      InventoryClient, PaymentClient, CatalogueClient, ResilientHttpClient, ServiceTokenProvider, DownstreamResponse
    repository/  12 JpaRepository : Customer, Order, OrderItem, OrderStatusHistory, Saga, Offer, Shipment, Delivery (2ᵉ dépôt sur l'entité Shipment), ShipmentLine, ShipmentEvent, DeliveryIncident, Courier (+ les projections SagaView, ShipmentSummary, qui ne sont pas des dépôts)
    entity/      11 entités + 2 classes de clé     mapper/ OrderMapper, CustomerMapper, SagaMapper, DeliveryMapper     exception/ TransientFailure     security/ Caller, RouteRules
```

Un dossier n'existe que s'il contient du code (pas de `client/` dans `stock-service`, dont les appels sortants n'existent pas ; pas d'`exception/` dans `payment-service`, qui réutilise `ApiException`).

## 3. Rôle de chaque couche

| Couche | Rôle | Interdit |
|---|---|---|
| `controller` | routes, droits (`@PreAuthorize`), validation des requêtes, délégation, réponse HTTP | SQL, entité JPA, orchestration |
| `dto` | contrat de l'API (`…Request` / `…Response`, `record`) | porter une entité |
| `service` | interface + `…Impl` : règles métier, cas d'usage, saga, idempotence, transactions locales | SQL brut, `JdbcClient` |
| `client` | appels inter-services : identité (jeton de service), délais, corrélation, erreurs traduites | règles métier |
| `repository` | `JpaRepository` : requêtes dérivées, JPQL, natives si PostgreSQL l'exige | règles métier |
| `entity` | `@Entity` : mappage explicite table/colonne/type, méthodes métier sur les états sensibles | setters publics sur les états, `@Data`, relation vers un autre domaine |
| `mapper` | entité / projection → DTO | accès aux données |
| `security`, `config`, `exception` | JWT et droits par route, propriétés, exceptions métier traduites en `application/problem+json` | — |

Un test de contrat (`tests/contract/test_layering.py`, 28 cas, sans réseau) fait respecter : pas de SQL ni de dépôt dans un contrôleur, pas d'entité importée par un contrôleur, `@Entity` seulement dans `entity/`, plus aucun `JdbcClient`, `ddl-auto: none`, `open-in-view: false`, paquets conformes aux chemins.

## 4. Parcours Controller → Service → Repository (exemple : réserver du stock)

1. `InventoryController.reserve` (`POST /v1/inventory/reservations`) : contrôle le rôle (`admin` ou `service_account`), valide le corps (`@Valid ReserveRequest`), exige `Idempotency-Key`, puis délègue à `IdempotencyService.execute(...)`.
2. `IdempotencyService` ouvre **une transaction** : `IdempotencyKeyRepository.insertIfAbsent` (SQL natif `INSERT … ON CONFLICT DO NOTHING`) désigne la requête gagnante ; le rejeu avec le même corps renvoie la réponse mémorisée, un corps différent donne `409 IDEMPOTENCY_KEY_REUSED`.
3. `InventoryServiceImpl.reserve` (`@Transactional`, rejoint celle-là) : crée l'entité `Reservation` (`saveAndFlush` : l'unicité « une réservation retenue par commande » se déclenche ici → `409 RESERVATION_EXISTS`) ; pour chaque produit **trié** (pas d'interblocage) : `StockLevelRepository.lockAvailability` (`SELECT … FOR UPDATE`), contrôle du disponible, `reserveQuantity` (UPDATE conditionnel `quantity_on_hand − quantity_reserved >= ?`, 0 ligne = perdu), ligne de réservation, `StockMovementRecorder.record` (mouvement + événement d'outbox + occupation de l'entrepôt).
4. Tout réussit ou tout est annulé (réservation, lignes, stock, mouvements, outbox, clé d'idempotence) : **une** transaction locale. `INSUFFICIENT_STOCK` lève une `ApiException` → retour arrière complet.
5. La réponse est relue par projection (`ReservationRepository.findHead` + `ReservationItemRepository.itemsOf`), convertie par `ReservationMapper` en `ReservationResponse` ; l'entité ne sort jamais du service.

La saga de commande (orders-service) enchaîne plusieurs de ces transactions locales par REST ; c'est elle, et non `@Transactional`, qui compense (libérer le stock si le paiement est refusé, rembourser puis libérer à l'annulation).

## 5. Opérations qui gardent du SQL explicite — et pourquoi

| Opération | Où | SQL | Raison |
|---|---|---|---|
| Idempotence : prendre la clé | `IdempotencyKeyRepository.insertIfAbsent` | natif `INSERT … ON CONFLICT DO NOTHING` | arbitre atomique entre deux requêtes simultanées |
| Stock : réception | `StockLevelRepository.upsertReceipt` | natif `INSERT … ON CONFLICT DO UPDATE` | upsert atomique que JPQL n'exprime pas |
| Stock : verrou d'une référence | `lockAvailability` | natif `… ORDER BY warehouse_id FOR UPDATE` | ordre de verrouillage stable (pas d'interblocage) et verrou exact |
| Stock : réserver / libérer / consommer / ajuster | `reserveQuantity`, `releaseReserved`, `consume`, `addQuantity` | JPQL `UPDATE … WHERE` conditionnel | jamais « lire puis `save()` » : les CHECK et le déclencheur de capacité restent le dernier garde-fou |
| Réservation : confirmer / libérer / consommer | `ReservationRepository.confirm/release/consume` | JPQL `UPDATE … WHERE status = …` | le nombre de lignes modifiées désigne le gagnant : le stock n'est rendu qu'une fois |
| Balayeur d'expiration | `ReservationRepository.expireDue` | natif `UPDATE … FOR UPDATE SKIP LOCKED RETURNING id` | plusieurs instances sans double traitement ni attente |
| Flux gRPC des mouvements | `StockMovementRepository.streamAfter*` | natif `(occurred_at, id) > (?, ?)` | comparaison de lignes servie par l'index `stock_movements_stream_idx` ; pagination par curseur |
| Exemplaires disponibles par produit | `UnitRepository.inStockByProduct` | natif `row_number() OVER (PARTITION BY …)` | « au plus N par produit » en une requête |
| Saga : créer, avancer, rouvrir, bail | `SagaRepository.start/compareAndSet/startCancellation/lease` | natif | compare-and-set sur `version` + échéances calculées par l'**horloge de la base** (une seule pour toutes les instances) ; concaténation jsonb |
| Commande : statut | `OrderRepository.lockStatus` (natif `FOR UPDATE`), `updateStatus` (JPQL CAS) | | transition conditionnelle à l'état attendu, la base refuse en plus toute transition interdite |
| Livraison : verrou et transitions | `DeliveryRepository.lock` (natif), `markReady/assign/…` (JPQL CAS) | | un perdant concurrent obtient 0 ligne → 409 |
| Livraison : évènements | `ShipmentEventRepository.append` | natif `INSERT … ON CONFLICT DO NOTHING` | l'index unique (envoi, clé) rend chaque action rejouable sans second évènement |
| Ticket de livraison | `ShipmentRepository.issueTicket/issueLines` | natif `INSERT … SELECT … ON CONFLICT` | une commande n'a jamais deux tickets ; une collision de numéro ne fait pas échouer la transaction |
| Offres : publication | `OfferRepository.lockTable/upsert` | natif | `LOCK TABLE … EXCLUSIVE` sérialise deux publications ; upsert |
| Écritures par entité (le reste) | `Payment`, `Unit`, `Reservation` (insert), `Customer`, `Courier`, `Order`… | JPA | méthodes métier sur l'entité, **toujours après un chargement sous verrou** quand l'état change |

Écarts de comportement mesurés ou possibles (à vérifier sur la pile, voir limites) : `payments.refunded_at`, `payment_attempts.completed_at`, `units.certified_at`, `units.installed_at` utilisent l'horloge applicative (`OffsetDateTime.now()`) au lieu de `now()` de la base ; les verrous JPA sont `FOR NO KEY UPDATE`.

## 6. Entités, relations, chargement

* Entités : constructeur sans argument `protected`, `@Getter`, **aucun `@Data`**, égalité sur l'identifiant seul (agrégats), pas de `toString` automatique ; modifications par méthodes métier (`Payment#refund`, `Unit#certify`, `Reservation#addItem`…).
* Relations (toutes **locales** au schéma) : `Payment 1—N PaymentAttempt` (cascade PERSIST/MERGE, `LAZY`), `Reservation 1—N ReservationItem`, `Order 1—N OrderItem`, `Order N—1 Customer`, `Shipment 1—1 Order`, `Shipment N—1 Courier`, `ShipmentLine N—1 Shipment/OrderItem`, `QualityCheck/UnitEvent N—1 Unit`. Toutes `LAZY` ; les pages chargent leurs jointures en une requête (`fetch join` dans la `Specification`) et les agrégats par une requête groupée.
* Historiques append-only (`quality_checks`, `unit_events`) : colonnes `updatable = false`, aucun setter ; le rôle d'exécution n'a de toute façon ni UPDATE ni DELETE.
* Vues (`stock_availability`, `warehouse_occupancy`) : entités `@Immutable`.
* Types : `CHAR(n)` → `@JdbcTypeCode(CHAR)`, `SMALLINT` → `@JdbcTypeCode(SMALLINT)`, `jsonb` → `String` JSON (+ `JsonMapper` dans le mapper), `text[]` → `List<String>` (`ARRAY`), colonne générée `line_total_cents` → `@Generated(INSERT)`, tables partitionnées (`stock_movements`) → identifiant par séquence, `occurred_at` rempli par la base.

## 7. Migrations de schéma

Autorité unique par schéma : les fichiers `V<n>__*.sql` du service propriétaire, appliqués par le job Compose `flyway-<schéma>` (rôle `*_owner`). **Rien n'a bougé** (aucune table ni colonne ajoutée, aucune migration modifiée ou déplacée). Hibernate valide le mappage (`validate`) dans les tests contre un schéma fraîchement migré (« base neuve ») et ne crée ni ne modifie jamais rien (`ddl-auto: none`). Tests : **base neuve** = base PostgreSQL jetable recréée à chaque passage de `scripts/maven_test.py` (bootstrap des rôles + 3 jeux de migrations Flyway) ; **base existante** = images reconstruites démarrées sur la base de la pile réelle (voir le dossier de preuves).

## 8. Révisions

Départ : `2e932b3`. Sauvegarde : étiquette `sauvegarde-avant-refonte-java-20261215` (même révision) ; fichiers non commités du dossier principal copiés hors dépôt. Migration faite dans un espace isolé (`git worktree`, branche `refonte-java-jpa`). Étapes : (1) reloop-common + base jetable, (2) payment-service, (3) stock-service, (4) orders-service, (5) garde d'architecture et documentation. Révision d'arrivée : `git log 2e932b3..refonte-java-jpa`.

## 9. Verrous : ce qui change, ce qui ne change pas

Un verrou demandé par JPA (`@Lock(PESSIMISTIC_WRITE)`) est émis par Hibernate sur PostgreSQL en **`FOR NO KEY UPDATE`** (constaté dans les journaux SQL) ; l'ancien SQL écrivait `FOR UPDATE`. Les verrous écrits en SQL natif (`… FOR UPDATE`, `FOR UPDATE SKIP LOCKED`) sont **inchangés**.

| Opération | Avant | Après | Même exclusion entre les écrivains ? | Preuve |
|---|---|---|---|---|
| Paiement : lecture avant écriture par commande / par identifiant (`PaymentRepository.lockByOrderId`, `lockById`) | `FOR UPDATE` | `FOR NO KEY UPDATE` (JPA) | oui : deux demandes pour la même commande s'attendent | test des 6 demandes simultanées = 1 paiement |
| Exemplaire : `UnitRepository.lockById` | `FOR UPDATE` | `FOR NO KEY UPDATE` (JPA) | oui | test de 2 réservations simultanées du même exemplaire (un seul gagnant) |
| Livreur : `CourierRepository.lockById` (capacité) | `FOR UPDATE` | `FOR NO KEY UPDATE` (JPA) | oui | test de 2 affectations simultanées sur un livreur de capacité 1 (une seule réussit) |
| Lignes de stock d'une référence (`lockAvailability`) | `FOR UPDATE` | **`FOR UPDATE`** (SQL natif) | identique | 8 réservations simultanées |
| Statut de commande (`OrderRepository.lockStatus`), livraison (`DeliveryRepository.lock`) | `FOR UPDATE` | **`FOR UPDATE`** (SQL natif) | identique | saga, annulations simultanées, livraison |
| Balayeur de réservations, bail de saga | `SKIP LOCKED`, compare-and-set | identiques (SQL natif) | identique | test d'expiration, test du bail |

Différence réelle : `FOR UPDATE` bloque aussi les contrôles de clé étrangère (`FOR KEY SHARE`) d'une autre transaction qui insérerait une ligne FILLE de la ligne verrouillée ; `FOR NO KEY UPDATE` ne les bloque pas. `FOR NO KEY UPDATE` reste en conflit avec lui-même et avec `FOR UPDATE` : **deux transactions qui verrouillent la même ligne par cette voie s'attendent toujours** (c'est ce que prouvent les tests de concurrence ci-dessus). Aucune des trois lignes concernées ne change de clé : un verrou « de clé » n'a donc aucun rôle métier ici. Effet : un peu moins d'attente (une transaction qui ajoute un évènement de livraison ou un historique pour une ligne déjà verrouillée n'attend plus). Aucune garantie métier n'en dépend : capacité d'un livreur, exclusivité d'un exemplaire, un seul paiement par commande, tous obtenus par l'exclusion entre verrouilleurs, inchangée.

