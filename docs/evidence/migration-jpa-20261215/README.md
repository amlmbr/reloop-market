# Migration JPA / Hibernate + Lombok des services Java — preuves (2026-12-15)

Décision : [ADR-040](../../adr/ADR-040-couches-jpa-et-lombok.md). Structure réelle : [structure-java-jpa.md](../../architecture/structure-java-jpa.md). Révision de départ **`2e932b3`** (branche `structure-backend-frontend-android`) ; travail dans un espace isolé (`git worktree`, branche `refonte-java-jpa`), étiquette de sauvegarde `sauvegarde-avant-refonte-java-20261215`. Rien n'a été poussé. La pile Docker en cours d'utilisation n'a pas été touchée pendant la migration du code.

## Anomalie connue, NON résolue (à ne pas confondre avec le résultat de cette migration)
503 intermittent `repairs-service → stock-service` (`BatchGetAvailability`, premier appel après redémarrage de stock-service, plus de 2 s) : voir `docs/evidence/diagnostic-20261213/README.md`. L'instrumentation gRPC ajoutée par `a2b230d` (`GrpcAuthInterceptor`, `inventory_grpc.py`) est **conservée telle quelle** ; délais et nouvelles tentatives **non modifiés**. Une passe verte, avant ou après cette migration, ne prouve pas que l'anomalie est corrigée.

## 1. Référence avant (2e932b3) — JUnit, Maven dans Docker (`scripts/maven_test.py`)
`junit-avant-2e932b3.log` : `reloop-common` 10, `stock-service` 10, `payment-service` 13, `orders-service` 27 = **60 tests, 0 échec** (`BUILD SUCCESS`).

## 2. Après — JUnit, dont les tests d'intégration sur PostgreSQL réel jetable
Base jetable (`scripts/java_sandbox.py`, recréée à chaque passage) : rôles, schémas et privilèges produits par le **même** bootstrap SQL que la pile, tables par les **mêmes** migrations Flyway (image `flyway/flyway:11.3.4`, rôle propriétaire de chaque schéma), service connecté avec son rôle d'exécution (`*_svc`, sans DELETE hors idempotence/outbox, sans UPDATE sur les historiques), Hibernate en `validate`. C'est donc aussi le test « **base neuve** » : migrations rejouées depuis zéro à chaque passage.

| Module | Avant | Après | dont intégration (PostgreSQL) |
|---|---|---|---|
| reloop-common | 10 | **17** | 7 (jsonb, idempotence : rejeu / corps différent / purge / annulation de clé, outbox transactionnelle) |
| payment-service | 13 | **21** | 8 (succès, refus + nouvelle tentative explicite, inconnu résolu, remboursement rejouable, 6 demandes simultanées = 1 paiement) |
| stock-service | 10 | **26** | 16 (capacité, jamais au-delà du disponible, retour arrière complet, **8 réservations concurrentes = 3 réussies exactement**, libération / consommation une seule fois, expiration, exemplaires : qualité, réparation, déclencheur SQL, installation, pagination, flux) |
| orders-service | 27 | **39** | 12 (saga complète, refus de stock, paiement refusé + compensation, résultat inconnu réconcilié + bail unique, annulation remboursée une fois, transitions, livraison de bout en bout, droits d'objet, pagination, offres, panier) |
| **Total** | **60** | **103** | **43** |

Dernière passe complète : `junit-orders-apres.log` (reloop-common 17 + orders 39, `BUILD SUCCESS`) ; chaque commit a de plus rejoué toute la chaîne du crochet `ci/hooks/pre-commit` : secrets, en-têtes, types TypeScript, unitaires Python et JavaScript, contrats OpenAPI / événements, JUnit de tous les modules (« 14/14 étapes réussies »).

**Base EXISTANTE** (`junit-base-existante-copie.log`) : les mêmes 103 tests, rejoués avec `python scripts/maven_test.py --existing-db` sur une **copie** des schémas `orders`, `inventory` et `payments` de la pile réelle (`pg_dump` en lecture seule : 70 commandes, 386 mouvements, 62 paiements, historique Flyway jusqu'à V4 de chaque schéma ; la pile n'a ni été modifiée ni redémarrée) : **103 passés, 0 échec**, mappage Hibernate `validate` accepté par le schéma réellement en service. Cela prouve la compatibilité avec une base déjà utilisée ; ce n'est pas encore le démarrage des images sur la pile (voir §4).

Garde d'architecture : `pytest tests/contract/test_layering.py` → **28 passés** (pas de SQL ni d'entité dans un contrôleur, `@Entity` seulement dans `entity/`, plus de `JdbcClient`, `ddl-auto: none`, `open-in-view: false`).

Défauts attrapés par la vérification contre le schéma réel pendant la migration (corrigés, aucune assertion métier modifiée) : colonnes `SMALLINT` mappées en entier (`discount_percent`, 2 entités) ; `@Immutable` incompatible avec les colonnes remplies par la base ; recherche de livraison par numéro de commande (conversion de type) ; un test de ma propre écriture avec une inégalité fausse (`is_low`) corrigé dans le test, pas dans le code.

## 3. Garanties métier vérifiées (sur PostgreSQL réel)
Pas de double réservation et pas de réservation au-delà du disponible (test concurrent) ; idempotence des commandes, réservations, paiements (rejeu, corps différent → 409) ; saga et compensations (refus de stock, paiement refusé, annulation après paiement : remboursement **une** fois, libération **une** fois) ; cohérence donnée métier / outbox (même transaction, retour arrière commun) ; transitions des commandes, livraisons (états gardés, perdants concurrents) et exemplaires ; mouvements de stock (deltas, correlation, occupation de l'entrepôt dans l'événement) ; propriété des ressources (404 sur la commande d'un autre client, livreur limité à ses missions).

## 4. Pile Docker réelle : images JPA effectivement exécutées
Images construites depuis la révision **`27c221a`** (branche `refonte-java-jpa`, dossier de travail propre) avec `docker compose -p reloop-market --profile core build orders-service stock-service payment-service`, puis `up -d --no-deps` sur la **base existante** de la pile (révision de la pile côté session d'origine : `2eb6999`, images précédentes construites depuis `a2b230d`, **conservées** sous les étiquettes `reloop-backup-{orders,stock,payment}-service:pre-jpa-2eb6999` pour un retour arrière) :

| Service | Étiquette | Identifiant d'image |
|---|---|---|
| orders-service | `reloop-orders-service:dev` | `e303234630b7` |
| stock-service | `reloop-stock-service:dev` | `ab149bf99907` |
| payment-service | `reloop-payment-service:dev` | `6460e5231c5f` |

Démarrage : les trois services sont `healthy`, Hibernate 7.4.13 initialisé, **0 journal ERROR/WARN**. Les trois autres modules ne sont pas des images (reloop-common est dans les trois jars). Aucun volume, aucune donnée, aucune migration de la pile n'a été touché ; seuls ces 3 conteneurs ont été recréés.

| Suite (une à la fois, pile réservée) | Référence avant (session d'origine) | Images JPA | Fichier |
|---|---|---|---|
| `tests/integration/services` (**passe complète**, 34 min 12 s) | 522 réussis, 10 ignorés | **522 réussis, 10 ignorés, 0 échec** | `pile-services-images-jpa.log` |
| `tests/integration/repairs` (**passe complète**, 16 min 18 s) | 81 réussis | **81 réussis, 0 échec** | `pile-repairs-images-jpa.log` |
| `tests/integration/data/test_pipeline.py` + `test_cart_abandonment.py` (**relance CIBLÉE de 22 tests**, 10 min 40 s : outbox → relais → Kafka → Spark → alertes avec les événements écrits par les images JPA) | — | 22 réussis | `pile-data-ciblee-images-jpa.log` |

Les 10 « ignorés » sont les mêmes qu'avant (tests Stripe : pas de clé de test dans l'environnement). La relance ciblée de `data` **n'est pas** une passe complète de la suite `data` (référence : 116 réussis) et ne doit pas être présentée comme telle.

## 5. Bilan demandé

**1. Migré / laissé en l'état.** Migrés : `reloop-common` (bibliothèque : outbox et idempotence), `payment-service`, `stock-service`, `orders-service`. Laissés en l'état, raisons : services Python (`catalog-service` + Strawberry GraphQL, `insights-service`, `repairs-service`, `assistant-service`, `auth-service`, `gateway-auth-service`) : ils ne sont pas Java et gardent leur ORM / SQL / Alembic ; NGINX + validateur JWT, Keycloak, MongoDB : responsabilités inchangées (consigne) ; `Backend/data/flink-alerts` : module Maven autonome Java 17 hors Spring, sans accès SQL relationnel ; composants de données (Spark, Kafka, outbox-relay) : hors périmètre. Le serveur gRPC de stock-service est migré côté accès aux données seulement ; son code gRPC et l'instrumentation de `a2b230d` sont **inchangés**.

**2. Entités et dépôts réellement utilisés** (24 entités, 24 dépôts) : *reloop-common* : `OutboxEvent`, `IdempotencyKey` / `OutboxEventRepository`, `IdempotencyKeyRepository`. *payment* : `Payment`, `PaymentAttempt` / `PaymentRepository`. *stock* : `StockLevel`, `StockAvailability` (vue), `WarehouseOccupancy` (vue), `StockMovement`, `Reservation`, `ReservationItem`, `Unit`, `QualityCheck`, `UnitEvent` / un dépôt par entité. *orders* : `Customer`, `Order` (nom JPQL `CustomerOrder`), `OrderItem`, `OrderStatusHistory`, `SagaInstance`, `CrossSellOffer`, `Shipment`, `ShipmentLine`, `ShipmentEvent`, `DeliveryIncident`, `Courier` / `CustomerRepository`, `OrderRepository`, `OrderItemRepository`, `OrderStatusHistoryRepository`, `SagaRepository`, `OfferRepository`, `ShipmentRepository`, `DeliveryRepository` (2ᵉ dépôt sur `Shipment`), `ShipmentLineRepository`, `ShipmentEventRepository`, `DeliveryIncidentRepository`, `CourierRepository`.

**3. SQL explicite conservé, avec raison de chaque opération** : tableau du §5 de [structure-java-jpa.md](../../architecture/structure-java-jpa.md) (idempotence `ON CONFLICT`, upsert de réception, `FOR UPDATE` ordonné, UPDATE conditionnels de réservation et de stock, balayeur `SKIP LOCKED`, flux gRPC par comparaison de lignes, fonction de fenêtre, compare-and-set de la saga avec horloge de la base, bail, verrous de statut et de livraison, transitions gardées, évènements `ON CONFLICT DO NOTHING`, ticket `INSERT … SELECT`, verrou de table des offres). Aucune de ces opérations n'est remplacée par `save()`.

**4. Préservation, avec preuve.**
| Garantie | Preuve |
|---|---|
| Pas de double réservation, pas de réservation au-delà du disponible | JUnit sur PostgreSQL réel : 8 réservations simultanées sur 10 unités = 3 réussies exactement, 1 unité restante, retour arrière complet sur refus ; suite `services` sur les images JPA (tests de concurrence et de rafale, 522 réussis) |
| Idempotence des commandes, réservations, paiements | JUnit (rejeu, corps différent → 409, annulation de la clé sur échec) ; suite `services` (`test_idempotency_purge`, rejeux de commandes, paiement, cart) |
| Saga et compensations | JUnit : saga complète, refus de stock, paiement refusé → stock libéré, inconnu → réconcilié + bail unique, annulation = un remboursement et une libération ; suite `services` (`test_orders_service`, `test_payment_service`, `test_stripe_flow`, pannes) et `repairs` |
| Cohérence donnée métier / outbox | JUnit : l'événement disparaît avec le retour arrière de la transaction ; les suites `services` et `repairs` assertent les lignes d'outbox ; relance ciblée `data` (22) : les événements écrits par les images JPA traversent relais, Kafka, Spark et déclenchent les alertes |
| Transitions des commandes, livraisons, réparations, exemplaires | JUnit (états gardés, perdants concurrents, déclencheur SQL de libération des exemplaires) ; suites `services` (`test_delivery`, `test_deliveries`) et `repairs` (`test_units`) |
| Mouvements de stock tracés | JUnit (deltas, corrélation, occupation de l'entrepôt dans l'événement) ; `test_stock_service`, `test_replay_stock` |
| Contrats REST / gRPC | aucun DTO, schéma ni route modifié ; `tests/contract` verts à chaque commit ; `test_contract_conformance`, gRPC (`repairs`) verts sur les images JPA |
| Droits et propriété des ressources | `test_role_matrix_new_routes`, `test_orders_service` verts sur les images JPA ; JUnit (404 sur la commande d'un autre client, livreur limité à ses missions) |
| Transactions | `open-in-view: false`, transactions programmatiques autour des appels HTTP de la saga, `@Transactional` ailleurs (ADR-040 §6) ; vérifiées indirectement par les tests de retour arrière ci-dessus |

**5. Résultats sur les images exécutées.** Révision de la branche : `27c221a` (puis la révision du commit de ce dossier de preuves). Images : voir le tableau ci-dessus. Passes complètes : `services` 522 réussis / 10 ignorés / 0 échec ; `repairs` 81 réussis / 0 échec. Relance **ciblée** : `data` 22 réussis (pipeline + panier abandonné). **Non rejouées** : suite `data` complète (référence 116), suite `db` (151 : le schéma et les migrations n'ont pas changé, aucune migration modifiée), suite `auth`, parcours navigateur Playwright (`customer` / `admin` : les routes, JSON et droits n'ont pas changé et passent par les mêmes contrôleurs, couverts par `services` via NGINX ; non rejoués dans le navigateur), comparaison `EXPLAIN` sur données réelles (jeu de données de 70 commandes : plans sans intérêt, non faite ; les requêtes de liste gardent la même forme `ORDER BY … OFFSET … FETCH` sur les mêmes index).

**Limites.** Les 503 intermittents `repairs-service → stock-service` (premier appel après redémarrage de stock-service) restent **non résolus** : cette migration ne les corrige pas et la passe `repairs` verte ne le prouve pas (l'anomalie est intermittente, une passe sans occurrence n'est pas une correction). Quatre horodatages (`refunded_at`, `completed_at` de tentative, `certified_at`, `installed_at`) viennent maintenant de l'horloge applicative ; les verrous JPA sont des `FOR NO KEY UPDATE` ; le démarrage de chaque service est plus long à cause d'Hibernate (non mesuré avec précision) ; DTO conservés en `record` (écart assumé, ADR-040 §9). Rien n'est fusionné dans `structure-backend-frontend-android`, rien n'est poussé.

## 6. Compléments de validation (branche `validation-jpa-20261215`)

**Test des 8 réservations simultanées, précisé** (`StockServiceIntegrationTest.concurrentReservationsNeverOversell`) : 8 commandes demandent chacune **3 unités** d'une même référence ; **disponible de départ : 10** (un entrepôt, réception de 10) ; attendu : **3 réussites** (3 × 3 = 9) et **5 refus** `INSUFFICIENT_STOCK` ; **stock final : 10 en main, 9 réservés, 1 disponible**. Assertions : pour chaque réussite, exactement 1 réservation `ACTIVE`, 1 ligne de 3, 1 mouvement `RESERVE` (reserved_delta +3, quantity_delta 0), 1 évènement `reservation.created` ; pour **chaque refus, zéro effet partiel** : 0 réservation, 0 ligne, 0 mouvement (référence `order-<id>`), 0 évènement d'outbox ; totaux de la référence : 3 lignes pour 9 unités, 4 mouvements (1 réception + 3 réservations) dont Σ reserved_delta = 9 et Σ quantity_delta = 10, 4 évènements `stock.movement` et 3 `reservation.created`, quantité réservée de la table `stock` = 9. Ces assertions n'existaient pas avant ce commit (le test contrôlait les comptes de réussites, le stock final et le nombre de réservations actives).

**Nouveaux tests de verrouillage** (même exclusion entre verrouilleurs malgré `FOR NO KEY UPDATE`, voir `structure-java-jpa.md` §9) : 2 réparations réservent le même exemplaire en même temps (1 gagnant, 1 `UNIT_NOT_AVAILABLE`) ; 2 affectations simultanées sur un livreur de capacité 1 (1 gagnant, 1 `COURIER_AT_CAPACITY`).

**Horloges** : `docs/architecture/horloges-jpa.md` (4 horodatages + fenêtre de 30 jours ramenés à l'horloge de la base, tests qui échouaient avant : `horloge-test-avant-correction.log`, `horloge-test-stock-avant-correction.log`).

**JUnit de la branche de validation** (base neuve, `scripts/maven_test.py`) : reloop-common 17, stock-service 28, payment-service 22, orders-service 41 = **108 tests, 0 échec** (103 sur la branche de migration + 5 nouveaux : 2 d'horloge, 1 de fenêtre de remise, 2 de verrouillage).

**Totaux harmonisés** : 24 entités et 24 `JpaRepository` (reloop-common 2/2, payment 2/1, stock 9/9, orders 11/12).

## 7. Passes sur les images construites depuis `4416498` (branche de validation) — journaux dans `validation/`
Images : orders `a3011df17a2a`, stock `efda23a7354e`, payment `d42b70d8ef18`, conteneurs en marche = exactement ces identifiants, jars embarqués contenant `DatabaseClock` (voir [`validation/images-4416498.txt`](validation/images-4416498.txt)). Chaque journal commence par la révision exécutée, les images et l'heure de début, et finit par l'heure de fin et la durée.

| Suite | Début → fin (UTC) | Durée | Résultat | Statut |
|---|---|---|---|---|
| `integration/services` (complète) | 16:03:09 → 16:37:25 | 2056 s | **522 réussis, 10 ignorés** (tests Stripe), 0 échec | valable |
| `integration/repairs` (complète) | 16:38:00 → 16:53:02 | 902 s | **81 réussis** | valable |
| `integration/db` (complète) | 16:53:13 → 16:54:47 | 94 s | **151 réussis** | valable |
| `integration/auth` (complète) | 16:54:51 → 16:58:35 | 224 s | **77 réussis** | valable |
| `integration/data` (complète, 1ʳᵉ passe) | 16:58:47 → 18:35:15 | 5788 s | 115 réussis, 1 échec (lecture Delta/MinIO) | **interrompue par une veille de 28 min 22 s : non retenue** ([détail](validation/data-interrompue-par-veille.md)) |
| `integration/data` (complète, **continue**, sur secteur, aucune veille) | 18:58:28 → 20:11:05 | 4357 s | **116 réussis, 0 échec** | **valable** (`validation/data-continue.log`) |
| parcours navigateur (Playwright, complète) | 20:11:08 → 20:50:46 | 2378 s | **211 réussis, 2 ignorés (Stripe), 1 échec** (photo produit dans la boutique : anomalie ouverte, cause NON établie ; voir `validation/navigateur-scenarios.md`) | valable ; échec non reproduit par une **relance ciblée** du seul fichier (6/6, `validation/navigateur-cible-photo.log`) — le résultat de la passe complète reste « 1 échec » ([scénarios et résultats](validation/navigateur-scenarios.md)) |

Le 503 intermittent `repairs-service → stock-service` reste non résolu ; ces passes vertes ne le corrigent pas (aucun 503 observé pendant ces passes, ce qui ne prouve pas sa correction : il est intermittent et lié au premier appel après redémarrage de stock-service).

