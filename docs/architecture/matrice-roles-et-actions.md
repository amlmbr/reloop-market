# Matrice des rôles et des actions (mise à jour 2026-12-10)

Les cinq rôles pédagogiques (`admin`, `analyst`, `logistics`, `sales`, `catalog_manager`) sont conservés. Extensions documentées : `customer` (front-office), `service_account` (technique, 5 min) et **`courier`** (livreur, ADR-031). Le contrôle est fait **côté serveur** (gateway pour le JWT, chaque service pour les droits, puis le contrôle d'objet) ; l'interface ne fait que ne pas proposer d'action vouée au refus.

| Action | admin | logistics | analyst | sales | catalog_manager | customer | courier |
|---|---|---|---|---|---|---|---|
| Lire les livraisons (liste, détail, compteurs) | oui | oui | oui | non | non | non | **seulement les siennes** |
| Marquer prête, affecter, réaffecter, désaffecter | oui | oui | non | non | non | non | non |
| Proposition d'affectation expliquée | oui | oui | non | non | non | non | non |
| Lancer un retour, réceptionner et contrôler un retour | oui | oui | non | non | non | non | non |
| Créer / activer / désactiver un profil livreur | oui | non | non | non | non | non | non |
| Lister les livreurs | oui | oui | oui | non | non | non | non |
| Prendre en charge, commencer, confirmer, signaler un incident | non | non | non | non | non | non | **seulement ses missions** |
| Déclarer sa disponibilité, lire son profil | non | non | non | non | non | non | oui |
| Suivre sa livraison (chronologie sans identité du livreur) | n/a | n/a | n/a | n/a | n/a | oui (sa commande) | non |
| Annuler une commande avant la prise en charge | oui | oui | non | oui | non | oui (la sienne) | non |

Règles : une livraison d'un autre livreur est « introuvable » (404) ; une commande d'un autre client aussi ; un livreur sans profil rapproché de son identité (issuer + sujet, unique) reçoit 403 ; un profil désactivé reçoit 403. Preuves : `tests/integration/services/test_deliveries.py` (droits, quantités, rejeu), `tests/e2e/specs/admin-deliveries.spec.ts`, `tests/e2e/specs/customer-delivery.spec.ts`.
Les lignes des **alertes**, **notifications** et **rapports hebdomadaires** seront ajoutées avec ces fonctions.
