# Saga de commande, idempotence, outbox et résilience

> État : **implémenté et vérifié** dans `orders-service`, `stock-service`, `payment-service` (Java 21, Spring Boot 4.1.2) avec
> PostgreSQL, Keycloak et les conteneurs réels (126 tests boîte noire (avec la gateway)). La publication de l'outbox vers Kafka n'est **pas** implémentée (incrément 4).
> **La Saga n'est pas une transaction ACID globale** : chaque étape est locale et idempotente, la cohérence entre services est obtenue par compensation.

## Parcours d'une commande (`POST /v1/orders`)
1. **Sécurité** : jeton validé (signature, issuer, audience, expiration) puis droits par route (filtre) ; un `customer` n'agit que pour le client commercial
   lié à son `(iss, sub)` — un `customer_id` du corps n'est jamais cru (403 s'il désigne un autre client).
2. **Idempotence** : `Idempotency-Key` obligatoire. Même clé + même corps → même résultat (réponse stockée, en-tête `Idempotent-Replay`) ; même clé + corps différent → 409.
3. **Validation serveur** : chaque produit est lu dans le catalogue (jeton technique) ; publié et actif sinon 422 ; le total est calculé côté serveur (aucun prix en entrée).
4. **Création atomique** (une transaction locale) : commande `PENDING`, lignes (snapshot SKU/nom/prix), historique, saga `STARTED`, événement `order.created` (outbox), point de reprise d'idempotence.
5. **Saga** (état persisté avant chaque étape) :

| État de la saga | Étape | Succès | Échec |
|---|---|---|---|
| `STOCK_RESERVING` | `inventory` réserve (clé `order-{id}-reserve-1`) | `STOCK_RESERVED` | stock refusé → `FAILED`, commande `CANCELLED` ; indisponible → reste bloquée, **reprise planifiée** (jamais un refus) |
| `PAYMENT_PENDING` | `payment` (clé `order-{id}-pay-1`), **sans retry automatique** | `SUCCEEDED` → confirmation de la réservation → `COMPLETED`, commande `PAID` | `DECLINED` → `COMPENSATING` ; timeout / 5xx / circuit ouvert → `PAYMENT_UNKNOWN` |
| `PAYMENT_UNKNOWN` | réconciliation : `GET /v1/payments?order_id=` | selon le résultat réel | 404 → redemande avec la même clé ; toujours inconnu → nouvelle réconciliation (backoff, jamais de refus automatique) |
| `COMPENSATING` | libération de la réservation (idempotente) | `COMPENSATED`, commande `PAYMENT_FAILED` | échec visible (`last_error`, `next_action = RETRY_RELEASE`), rejoué avec backoff ; `COMPENSATION_FAILED` après 8 essais, toujours rejoué |

Un paiement **réussi** dont la réservation est perdue passe en `COMPENSATION_FAILED` sans libération automatique : remboursement manuel (cas rare, visible dans `/v1/diagnostics`).

## Annulation d'une commande payée (ADR-028)
`COMPLETED` -> `CANCELLING` -> `CANCELLED`, déclenchée par `POST /v1/orders/{id}/cancel` (motif obligatoire) tant que le livreur n'a pas pris le colis. Le statut de la commande passe
d'abord atomiquement à `CANCELLING` (la logistique ne peut plus expédier), puis la saga rembourse le paiement simulé (`order-{id}-refund-1`), libère la réservation et publie
`order.cancelled`. Rejouable ; deux demandes simultanées ne remboursent qu'une fois. Course avec la prise en charge : `COMPENSATION_FAILED` visible (« remboursé mais colis pris »).

## Garanties
- **Pas de double réservation** : mise à jour du stock sous verrou de ligne (`SELECT … FOR UPDATE`, ordre de verrouillage stable) + `UPDATE` conditionnel + CHECK `reserved ≤ on_hand` en dernier recours.
  Testé : dernière pièce disputée par 2 requêtes → un seul succès ; 20 requêtes pour 5 pièces → 5 succès exactement.
- **Pas de double libération** : `UPDATE reservations … WHERE status IN ('ACTIVE','CONFIRMED')` — seul l'appelant qui change le statut décrémente `quantity_reserved`. 8 libérations concurrentes → 1 effet.
- **Pas de double paiement** : un paiement par commande, une seule tentative `SUCCEEDED` (index unique), clé d'idempotence par tentative. Un timeout laisse le résultat inconnu ; on le **consulte**, on ne repaie pas.
- **Reprise après redémarrage** : l'état est dans `saga_instances`. Un réconciliateur (3 s) reprend les sagas dont `next_action_at` est échu ; chaque saga porte une reprise de sécurité à +60 s si l'exécutant disparaît.
  Testé : orders-service redémarré pendant une panne du stock, la commande aboutit après le retour du stock.
- **Pas de double exécution** : verrou optimiste (`saga_instances.version`) ; un second exécutant (requête répétée ou réconciliateur) s'arrête à sa première écriture sans toucher à la commande.
  (Un défaut de course 500 a été trouvé par test concurrent répété et corrigé.)
- **Outbox** : événements (`order.created`, `reservation.created`, `stock.movement`, `payment.succeeded|declined`) écrits **dans la même transaction** que la donnée. Un échec d'écriture annule aussi la donnée : pas d'événement perdu après une écriture réussie.
  **Limite** : le relais Kafka n'existe pas encore ; les événements restent en base (`published_at IS NULL`).

## Résilience des appels sortants (Resilience4j 2.3.0, API programmatique)
- **Timeout** : connexion 1 s, lecture 2 s (configurable). **Bulkhead** : 10 appels concurrents par dépendance. **Circuit breaker** : fenêtre de 10 appels, ouverture à ≥ 50 % d'échecs techniques (min. 5), 10 s avant demi-ouverture ; seuls les échecs **techniques** comptent, jamais un 4xx métier.
- **Retry** (3 essais, backoff exponentiel) **uniquement** pour les lectures et les opérations portant une clé d'idempotence ; jamais pour la création d'un paiement.
- Démonstration vérifiée : `stock-service` arrêté → commandes en attente (pas annulées), circuit `OPEN` visible dans `GET /v1/diagnostics`, échec immédiat (< 1,5 s) circuit ouvert, puis retour à `CLOSED`/`HALF_OPEN` après redémarrage.

## Identité technique et utilisateur
Les étapes de la Saga s'exécutent avec le jeton **Client Credentials** du client confidentiel `reloop-orders-service` (rôle `service_account`, 5 min). L'utilisateur d'origine est tracé
(en-tête informatif `X-On-Behalf-Of`, journal d'historique) mais **n'est jamais utilisé comme identité** par les services appelés, et le jeton technique n'est jamais substitué aux contrôles d'objet d'orders-service.

## Simulation (démonstration et tests uniquement)
`X-Simulate-Payment: decline | unknown | slow-success` n'est honoré que si `RELOOP_SIMULATION_ENABLED=true` (activé dans `docker-compose.yml` de développement, **désactivé par défaut**). Le paiement reste intégralement simulé (`provider = SIMULATED`, aucune donnée de carte).

## Limites connues
- Publication Kafka de l'outbox, notifications et remboursements : non implémentés.
- Pas de rafraîchissement automatique du catalogue en cas de changement de prix entre le panier et la commande (le prix est lu à la création de la commande).
- Le réconciliateur est un `@Scheduled` mono-instance par défaut ; le bail SQL protège plusieurs instances mais ce cas n'a pas été testé.
- Le circuit breaker n'est pas encore exposé en métrique Prometheus (incrément 4).

## Règle de refus du paiement simulé (démonstration)
Le Word cite un refus au-dessus de **200 €** comme règle d'EXEMPLE. Ici, `payment-service` refuse un paiement dont le montant dépasse un seuil **configurable** :
variable `RELOOP_PAYMENTS_DECLINE_ABOVE_CENTS` (défaut **2 000 000 centimes = 20 000 €**, afin que les commandes de démonstration de plusieurs pièces aboutissent).
Pour reproduire l'exemple du sujet : `RELOOP_PAYMENTS_DECLINE_ABOVE_CENTS=20000` (200 €). Un refus déclenche la compensation (réservation libérée) ; une nouvelle tentative doit être
explicite (`business_retry`) et ne produit jamais un second paiement ni une seconde réservation. Le mode simulé peut aussi forcer un refus ou un délai (tests de panne).
