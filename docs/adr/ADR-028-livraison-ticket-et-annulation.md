# ADR-028 — Livraison : ticket de suivi et annulation avec motif avant la prise en charge

Date : 2026-12-09 · Statut : accepté et appliqué (demandé par l'utilisateur)

## Contexte
Une commande payée n'avait ni numéro de suivi ni possibilité d'annulation. Le client doit pouvoir suivre sa livraison avec un ticket, et annuler tant que le livreur
n'a pas pris le colis, en donnant un motif.

## Décision
**Ticket et suivi** (`orders-service`, migration V3)
- Table `shipments` : un envoi par commande payée, ticket `LIV-AAAAMMJJ-XXXXXX` (6 caractères sans 0, O, 1, I, L), unique en base, émis dans la transaction qui passe
  la commande à `PAID`. Les commandes déjà payées ont reçu un ticket déterministe à la migration.
- Le transporteur est **simulé** : aucun colis réel. La prise en charge par le livreur est le passage logistique « expédiée » (le stock réservé est alors consommé).
- Le suivi est lu dans `GET /v1/orders/{id}` (`shipment` : ticket, étapes datées, `can_cancel`) ; le ticket est aussi dans la liste des commandes.

**Annulation** (`POST /v1/orders/{id}/cancel`, motif obligatoire : changement d'avis, erreur, mauvaise pièce, prix moins cher, délai trop long, ou « autre » avec texte)
1. Autorisée seulement si la commande est `PAID` ou `PREPARING` et le colis pas encore pris. Un client n'annule que ses commandes (404 sinon) ; un rôle sans droit : 403.
2. Le statut passe atomiquement à `CANCELLING` : la logistique ne peut plus expédier.
3. La saga (`CANCELLING`) rembourse le paiement **simulé** (`payment-service` : `POST /v1/payments/{id}/refund`, clé `order-{id}-refund-1`), remet le stock (libération de la
   réservation confirmée), puis la commande passe à `CANCELLED` et l'événement `order.cancelled` est publié.
4. Rejouable : deux demandes simultanées ne remboursent et ne libèrent qu'une fois (testé).

**Événements** : `order.cancelled` et `payment.refunded` (contrat `envelope.v1.json`, pipeline Spark mis à jour ; vérifié : acceptés, pas mis en quarantaine).

**Assistant client** : il dit si une pièce est en stock, liste les commandes livrées et en cours avec leurs tickets, donne le suivi, et explique si une commande est annulable.
Il **n'annule rien** à la place du client : il ouvre la page de la commande, où le client choisit le motif et confirme. L'identité vient de la session, jamais d'un
identifiant tapé dans le message.

## Limites
- Course entre l'annulation et la prise en charge dans la même milliseconde : le remboursement peut avoir eu lieu alors que le stock est déjà consommé. L'état
  `COMPENSATION_FAILED` (« remboursé mais colis pris ») est visible dans le diagnostic ; la reprise est manuelle.
- Les indicateurs de ventes du pipeline ne déduisent pas encore les remboursements : ils sont dans le lac, pas dans les agrégats.
- Les commandes de démonstration sans saga ne peuvent pas être annulées (409).
- Transporteur, livraison et remboursement sont simulés.

Preuves : `ShipmentTrackingTest.java`, `tests/integration/services/test_delivery.py` et `test_burst_services.py` (pile réelle), `customer-delivery.spec.ts` (navigateur),
`test_customer_commerce_live.py` (chatbot).
