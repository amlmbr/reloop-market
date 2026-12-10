# ADR-031 — Livraison : livreurs, affectation, machine à états, incidents et retours

Statut : acceptée, 2026-12-10. Backend et tests d'intégration réalisés et vérifiés ; interfaces (rubrique Livraisons du back-office, suivi client enrichi, espace livreur) : voir `docs/progress.md` pour l'état.

## Contexte
La V3 donnait un envoi par commande payée (ticket `LIV-…`, prise en charge, livraison, annulation avant prise en charge), sans livreur, sans affectation, sans tentative ni incident.

## Décisions
- **Le service Commandes possède la livraison** : on étend `shipments` (migration orders V4), on ne crée pas de service doublon. Le paiement reste la source de vérité du service Paiement : aucun état de livraison ne dit « payé ».
- **Machine à états contrôlée par le serveur** (`DeliveryStateMachine`, bornée aussi par un CHECK en base) : `TICKET_ISSUED` (à préparer) → `READY` → `ASSIGNED` → `PICKED_UP` → `IN_DELIVERY` → `DELIVERED` ; `IN_DELIVERY` → `FAILED_ATTEMPT` → nouvelle tentative (3 au plus) ou `RETURNING` → `RETURNED` ; annulation `TICKET_ISSUED | READY | ASSIGNED` → `CANCELLED`, jamais après la prise en charge. L'expédition directe par la logistique (sans livreur) reste possible (chemin historique) et est tracée.
- **Couplage avec la commande** : la prise en charge fait passer la commande à `SHIPPED` et consomme le stock réservé une seule fois ; la confirmation la fait passer à `DELIVERED` ; la réception d'un retour la fait passer à `RETURNED` (nouveau statut). Un colis en transport n'est **jamais** remis en stock ; la réception d'un retour n'incrémente **aucun** stock automatiquement : un colis conforme devient candidat à la réception de stock habituelle, un colis abîmé est écarté (limite assumée, voir ci-dessous).
- **Livreurs** : table `couriers` (zones = départements desservis, capacité, disponibilité **déclarée par le livreur**, profil actif). Le profil métier est distinct de l'identité Keycloak ; le rapprochement (issuer, sujet) est unique et vérifié côté serveur à chaque appel. Rôle Keycloak `courier` ; clients OIDC : `reloop-admin-web` (web) et `reloop-admin-mobile` (public, PKCE, redirection `reloopadmin://auth/callback`, **aucun secret**).
- **Affectation** : une seule affectation concurrente gagne (verrou de la livraison puis du livreur, mise à jour gardée par l'état ; les perdantes reçoivent 409). Règles dures : profil actif, capacité. Règles souples (zone, disponibilité déclarée) : un **motif obligatoire** est exigé et conservé. Réaffectation et désaffectation : motif obligatoire, tracé avec l'ancien livreur. **Proposition expliquée** (`GET /v1/deliveries/{id}/suggestion`) par règles simples (zone, disponibilité, capacité, charge) : aucun trajet optimal n'est calculé (ni carte ni distances) et elle n'affecte rien.
- **Quantités** : `shipment_lines` ; jamais plus que la quantité commandée (CHECK + service) ; la livraison partielle est refusée (le livreur signale un incident).
- **Rejeu** : chaque action renvoie l'état déjà atteint sans second effet ; une clé `Idempotency-Key` facultative est mémorisée dans l'historique (`shipment_events`, index unique) ; un événement est ajouté dans la transaction du changement d'état.
- **Droits** : logistique et administration affectent, réaffectent, lancent les retours ; l'analyse lit seulement ; le livreur ne voit et ne modifie **que** ses missions (celles des autres sont « introuvables », 404) ; le client voit sa chronologie sans identité du livreur (un échec n'expose que le type d'incident) ; un client n'accède pas à `/v1/deliveries`.

## Preuves
JUnit `DeliveryStateMachineTest` (10) ; intégration `tests/integration/services/test_deliveries.py` (11 : flux complet, ordre des transitions, capacité et motifs, droits, tentatives/retour sans remise en stock, quantités, annulation avant/après prise en charge, rejeu par clé, proposition, compteurs) ; envois simultanés `test_burst_services.py` (3 : profil unique, une seule affectation gagne, chaque action simultanée n'a qu'un effet) ; contrats OpenAPI et couverture d'idempotence (53).

## Limites
- Remise en stock d'un retour **non automatisée** (décision : passer par la réception de stock existante) ; aucun remboursement automatique d'un retour.
- Pas de suivi GPS ni d'estimation de livraison (aucune donnée) ; transporteur simulé.
- Les livreurs de démonstration sont synthétiques (graine) ; `courier.a` / `courier.b` sont des comptes de développement du realm importé.
- La proposition ne tient pas compte de la distance ni d'une fenêtre horaire.
- Événements Kafka de livraison (pour l'architecture Lambda / alertes) : **non encore publiés** (étape suivante).
