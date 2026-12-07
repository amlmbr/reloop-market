# ADR-023 — REST : liens, Location, dépréciation ; GraphQL : DataLoaders

Date : 2026-12-07 · Statut : accepté et appliqué

## REST
- **HATEOAS** : les ressources client, commande, ligne de stock, réservation, paiement, exemplaire et réparation portent `_links`
  (`self` toujours ; les actions dépendent de l'état). Un lien n'est pas une autorisation : le droit est vérifié à l'appel.
- **`Location`** sur chaque POST qui répond 201. Un rejeu idempotent répond 200 : il ne crée rien et ne renvoie pas `Location`.
- Deux lectures ajoutées pour que `Location` mène quelque part : `GET /v1/customers/{id}`, `GET /v1/inventory/reservations/{id}`.
- **`Deprecation` (RFC 9745) / `Sunset` (RFC 8594) / `Link`** posés par la passerelle d'après `Backend/gateway/deprecations.conf`.
  Une route est dépréciée depuis le 2026-12-07 : `POST /v1/assistant/local/probe`, remplacée par `POST /v1/assistant/providers/local/probe`,
  arrêt prévu le 2027-06-07. Elle reste servie jusque-là.
- Limite : les listes et les ressources de l'assistant ne portent pas `_links`.

## GraphQL
`Product.availability` est résolu par un **DataLoader** (un par requête) : toutes les demandes d'une même requête deviennent un seul appel gRPC
`BatchGetAvailability`. Sans lui, une page de 40 produits ferait 40 appels (problème N+1).
- Le jeton transmis est celui de l'appelant ; stock-service applique ses droits. Le rôle `customer` est ajouté à cette méthode, comme sur le
  REST `GET /v1/availability`. Les exemplaires restent réservés au personnel.
- Stock injoignable : champ `null` et erreur `STOCK_UNAVAILABLE` — inconnu, jamais zéro. Le catalogue ne stocke aucune quantité.
- Les applications web n'utilisent pas encore ce champ (elles appellent le REST).

`Product.compatibleProducts` (autres références publiées partageant un modèle d'équipement validé, 6 au plus) utilise un second DataLoader : une
seule requête MongoDB pour toute la page au lieu d'une par produit.

Preuves : `tests/integration/services/test_rest_hypermedia.py`, `test_gateway_deprecation.py`, `test_catalog_availability.py`,
`Backend/services/catalog-service/tests/unit/test_availability_loader.py`, `test_compatible_loader.py`.
