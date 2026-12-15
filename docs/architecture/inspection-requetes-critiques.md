# Inspection des requêtes critiques (préparation) — services Java JPA

**Statut : préparation seulement.** Rien n'est mesuré ici sur un environnement isolé. Les nombres de requêtes SQL ci-dessous sont des **estimations par lecture du code** ; la colonne « à mesurer » dit ce qu'il faudra relever. Mesure prévue après les passes sur la pile : environnement isolé (volumes et ports propres), image de **référence** `reloop-backup-*:pre-jpa-2eb6999` (JdbcClient) contre image JPA, mêmes données, mêmes appels.

## 1. Méthode de mesure prévue
1. Compter les instructions réellement envoyées : `hibernate.generate_statistics=true` + `Statistics#getPrepareStatementCount()` en test (JPA), et `log_statement = 'all'` / `pg_stat_statements` côté PostgreSQL (les deux versions, y compris JdbcClient).
2. Pour chaque cas d'usage : nombre d'instructions, de lectures, d'écritures, de verrous, durée, `EXPLAIN (ANALYZE, BUFFERS)` des requêtes de liste.
3. Jeux de données : celui de la pile (70 commandes) est trop petit pour que les plans soient parlants ; prévoir un jeu ≥ 50 000 commandes / 500 000 mouvements dans l'environnement isolé uniquement.

## 2. Requêtes JPA / JPQL / natives sensibles
| Module | Requête | Nature | Risque à surveiller |
|---|---|---|---|
| common | `IdempotencyKeyRepository.insertIfAbsent` | native `ON CONFLICT DO NOTHING` | arbitre de la concurrence ; aucune lecture avant |
| common | `deleteExpired`, `purgeExpired` | JPQL `DELETE … expires_at < CURRENT_TIMESTAMP` | balayage par index `idempotency_expires_idx` |
| stock | `StockLevelRepository.lockAvailability` | native `… FOR UPDATE` ordonné | ordre de verrouillage, durée du verrou |
| stock | `reserveQuantity/releaseReserved/consume/addQuantity` | JPQL `UPDATE` conditionnels | doivent rester **une** instruction chacun |
| stock | `ReservationRepository.confirm/release/consume` | JPQL `UPDATE … WHERE status = …` | gagnant unique (compte de lignes) |
| stock | `ReservationRepository.expireDue` | native `UPDATE … SKIP LOCKED RETURNING` | 50 lignes au plus par passage |
| stock | `StockMovementRepository.streamAfter*` | native `(occurred_at, id) > (?, ?)` | utilisation de `stock_movements_stream_idx` sur la table partitionnée |
| stock | `UnitRepository.inStockByProduct` | native `row_number() OVER` | taille de l'ensemble trié |
| stock | `InventoryServiceImpl.stock/movements` (Specification + count) | JPA | `COUNT(*)` + `OFFSET` : coût croissant avec la page |
| stock | `ReservationItemRepository.itemsOfAll` | JPQL `IN :ids` | 200 identifiants au plus |
| orders | `SagaRepository.compareAndSet/lease/startCancellation/start` | natives | `WHERE version = ?`, horloge de la base |
| orders | `OrderRepository.lockStatus`, `updateStatus` | native `FOR UPDATE`, JPQL CAS | verrou tenu pendant `ensureStatus` |
| orders | `OrderRepository` (page, Specification) + `ticketsOf` | JPA + 1 requête groupée | **N+1 évité** : à confirmer par comptage |
| orders | `DeliveryRepository` (page Specification avec `fetch` commande/client/livreur) + `quantitiesOf` | JPA | pagination avec jointures `ToOne` (pas de pagination en mémoire attendue) ; `LIKE '%…%'` non indexé |
| orders | `DeliveryRepository.findResponse` (sous-requête de quantité) | JPQL projection | sous-requête corrélée par ligne |
| orders | `ShipmentEventRepository.append`, `ShipmentRepository.issueTicket/issueLines` | natives `ON CONFLICT` / `INSERT … SELECT` | idempotence des évènements |
| orders | `OfferRepository.findRecentlyBought/Ordered` | JPQL agrégat, fenêtre `CURRENT_TIMESTAMP - 30 day` | jointure `order_items` ⨝ `orders` ; index `orders_customer_created_idx` |
| orders | `OfferRepository.lockTable/upsert` | natives | verrou de table exclusif : publications rares |
| payment | `PaymentRepository.lockByOrderId/lockById` | JPA `FOR NO KEY UPDATE` | verrou tenu pendant un appel Stripe (`refund`, `checkoutSession`, `syncWithStripe`) — **comportement d'origine conservé**, à surveiller |

## 3. Nombre de requêtes SQL par cas d'usage (estimation ; « mesuré » à remplir)
| Cas d'usage | Estimation JPA | Détail | Mesuré (JPA / JdbcClient) |
|---|---|---|---|
| `POST /v1/inventory/reservations` (1 ligne, 1 entrepôt) | ≈ 17 | idempotence 2 + réservation 1 + par ligne : verrou 1, UPDATE 1, ligne 1, mouvement (séquence + insert + occupation + outbox) 4 + outbox réservation 1 + relecture 2 + clôture idempotence 1 | à mesurer |
| `…/reservations/{id}/release` | ≈ 10 | UPDATE conditionnel 1, lignes 1, par ligne : UPDATE 1 + mouvement 4, relecture 2 | à mesurer |
| Expiration (`expireDue`, 1 réservation) | ≈ 8 | 1 + lignes + par ligne mouvement | à mesurer |
| Contrôle qualité réussi d'un exemplaire | ≈ 22 | verrou, contrôle, réception de stock (upsert + mouvement 4 + relecture), UPDATE exemplaire, historique, outbox, détail (3) | à mesurer |
| `POST /v1/payments` (simulé) | ≈ 12 | idempotence 2, verrou, INSERT paiement, INSERT tentative, UPDATE tentative + paiement, outbox, relecture, clôture | à mesurer |
| `POST /v1/orders` (2 lignes) | ≈ 20 hors saga | idempotence, prix (3), commande + 2 lignes, historique, saga, outbox, point de reprise | à mesurer |
| Saga complète d'une commande (5 transactions locales) | ≈ 35 au total | à mesurer par étape | à mesurer |
| `GET /v1/orders` (page de 20) | 3 (page, comptage, tickets) | pas de requête par commande | à mesurer |
| `GET /v1/deliveries` (page de 20) | 4 (page+jointures, comptage, quantités, compteurs) | idem | à mesurer |
| `GET /v1/inventory/reservations` (200) | 2 (+1 comptage éventuel) | d'origine : 1 + 2 × 200 | à mesurer |
| `GET /v1/couriers` | 1 | charge calculée dans la requête (d'origine : 1 + N) | à mesurer |

## 4. Risques N+1 à mesurer
1. `OrderMapper.toResponse` lit `o.getCustomer().getId()` sur une association `LAZY` : doit se faire **sans** requête (identifiant du mandataire). Si Hibernate initialise le mandataire, N requêtes supplémentaires par page → à vérifier (mesure : 0 `SELECT … FROM customers` pendant `GET /v1/orders`).
2. `Payment.getAttempts()` : 1 requête par paiement lu (collection paresseuse) — attendu, pas par ligne d'une liste.
3. `DeliveryMapper.toResponse` : doit trouver commande, client et livreur déjà chargés par les `fetch` de la Specification (0 requête par ligne).
4. `StockMapper` / `UnitMapper` : aucune association parcourue ; `QualityCheck.unit` et `UnitEvent.unit` ne sont jamais déréférencés dans le mapper.
5. `Reservation.items` (collection) n'est jamais lue pour les réponses (projection `itemsOf`) : à confirmer par comptage.

## 5. Limites de transaction : qui est dans quelle transaction
| Cas d'usage | Transaction | Hors transaction |
|---|---|---|
| Réservation, libération, consommation, réception, ajustement (stock) | `@Transactional` du service (REST : dans la transaction ouverte par `IdempotencyService.execute` via `TransactionTemplate`) : idempotence + métier + mouvement + outbox ensemble | sérialisation JSON de la réponse HTTP |
| Balayeur d'expiration | `@Transactional` `expireDue` (une transaction pour toutes les réservations traitées, 50 au plus) | planification `@Scheduled` |
| Lectures gRPC (disponibilité, exemplaires, flux de mouvements) | une transaction en lecture seule **par paquet** (`movementsAfter`) | conversion protobuf, contrôle d'écoulement du client |
| Paiement : création, remboursement, consultation, session Stripe, webhook | `@Transactional` du service ; **l'appel HTTP à Stripe est DANS la transaction** (verrou de la ligne tenu pendant l'appel, comportement d'origine) | — |
| Commande : création | 1 `TransactionTemplate` pour la commande, ses lignes, l'historique, la saga, l'outbox et le point de reprise ; lecture du **catalogue (HTTP) AVANT, hors transaction** | prix du catalogue, saga ensuite |
| Saga (`OrderSagaServiceImpl`) | une petite transaction par transition (`persist` + statut + ticket/outbox quand nécessaire) | **tous les appels HTTP** à stock-service et payment-service |
| Annulation, transition logistique | une transaction pour le changement de statut, le motif, la saga ; **l'appel `consume` du stock précède, hors transaction** | appels HTTP, `saga.advance` |
| Livraison (affectation, réaffectation, retour…) | `TransactionTemplate` autour du verrou de la livraison, du livreur, de l'UPDATE conditionnel et de l'évènement | lecture du détail renvoyé |
| Prise en charge, confirmation | via `OrderService.advance` : appel stock hors transaction, puis transaction commune statut + preuve + évènement | — |
| Publication d'offres | `@Transactional` : verrou de table, désactivation, upserts | — |
| Lectures de listes, détails | `@Transactional(readOnly = true)` (une session, un instantané par appel) | — |
| `open-in-view` | **désactivé** : aucune session ne reste ouverte entre le contrôleur et la réponse | — |

Risques de limites à vérifier : (a) verrou de paiement tenu pendant un appel Stripe lent ; (b) transactions de lecture seule qui s'étendent sur plusieurs requêtes d'une même page (instantané cohérent mais plus long) ; (c) `unexpire`/balayeur sur 50 réservations dans une seule transaction (durée) ; (d) absence de transaction englobant la saga : par construction, c'est la saga, pas `@Transactional`, qui compense.
