# ADR-023 — REST : liens, Location, dépréciation ; GraphQL : DataLoaders

Date : 2026-12-07 · Statut : accepté et appliqué

## REST
- **HATEOAS** : les ressources client, commande, ligne de stock, réservation, paiement, exemplaire et réparation portent `_links`
  (`self` toujours ; les actions dépendent de l'état). Un lien n'est pas une autorisation : le droit est vérifié à l'appel.
- **`Location`** sur chaque POST qui répond 201. Un rejeu idempotent répond 200 : il ne crée rien et ne renvoie pas `Location`.
- Deux lectures ajoutées pour que `Location` mène quelque part : `GET /v1/customers/{id}`, `GET /v1/inventory/reservations/{id}`.
- **`Deprecation` (RFC 9745) / `Sunset` (RFC 8594) / `Link`** posés par la passerelle d'après `Backend/gateway/deprecations.conf`.
  Une route est dépréciée depuis le 2026-12-07 : `POST /v1/assistant/local/probe`, remplacée par `POST /v1/assistant/providers/local/probe`,
  arrêt annoncé le 2027-06-07, **avancé au 2026-12-08** : la route est retirée du service et du contrat ; la passerelle répond **410** avec `Sunset` et le lien vers la remplaçante.
  Le mécanisme reste automatique pour une prochaine route : à partir de sa date, 410 sans redéploiement (comparaison de l'horloge, `deprecations.conf` ; la date de la règle est vérifiée égale à `Sunset` par un test de contrat).
- Limite : les listes et les ressources de l'assistant ne portent pas `_links`.

## GraphQL
`Product.availability` est résolu par un **DataLoader** (un par requête) : toutes les demandes d'une même requête deviennent un seul appel gRPC
`BatchGetAvailability`. Sans lui, une page de 40 produits ferait 40 appels (problème N+1).
- Le jeton transmis est celui de l'appelant ; stock-service applique ses droits. Le rôle `customer` est ajouté à cette méthode, comme sur le
  REST `GET /v1/availability`. Les exemplaires restent réservés au personnel.
- Stock injoignable : champ `null` et erreur `STOCK_UNAVAILABLE` — inconnu, jamais zéro. Le catalogue ne stocke aucune quantité.
- L'application client l'utilise sur l'accueil, le catalogue, la fiche produit, les favoris et le panier (disponibilité inconnue affichée comme
  telle). Favoris et panier lisent leurs références en **une requête** `productsByIds` (lots de 100 au plus, mêmes règles de visibilité) au lieu
  d'une requête REST par produit. Un favori retiré du catalogue est désormais signalé et peut être enlevé de la liste (il disparaissait sans message).

`Product.compatibleProducts` (autres références publiées partageant un modèle d'équipement validé, 6 au plus) utilise un second DataLoader : une
seule requête MongoDB pour toute la page au lieu d'une par produit. La fiche produit les affiche (« Pièces pour les mêmes équipements »).

Preuves : `tests/integration/services/test_rest_hypermedia.py`, `test_gateway_deprecation.py`, `test_catalog_availability.py`,
`Backend/services/catalog-service/tests/unit/test_availability_loader.py`, `test_compatible_loader.py`.
