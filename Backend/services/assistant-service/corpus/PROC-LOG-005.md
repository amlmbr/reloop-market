---
document_id: PROC-LOG-005
title: Prise en charge par le livreur et annulation d'une commande payée
version: 1
roles: admin, logistics, sales, analyst
synthetic: true
---
## Prise en charge par le livreur
Passer une commande de « en préparation » à « expédiée » signifie que le livreur a pris le colis : le stock réservé est consommé et le ticket de livraison passe à « pris en charge ». À partir de là, le client ne peut plus annuler.

## Annulation d'une commande payée
Avant la prise en charge, le client, un commercial ou un administrateur peut annuler avec un motif obligatoire. La commande passe à « annulation en cours » et la logistique ne peut plus l'expédier. Puis le paiement est remboursé en simulation et le stock est remis, et la commande devient « annulée ». L'opération est rejouable : deux demandes simultanées ne remboursent qu'une fois.

## Annulation en échec
Si le colis est pris au même instant, l'annulation peut échouer après le remboursement : la saga passe à « compensation en échec » avec le message « remboursé mais colis pris ». C'est visible dans le diagnostic d'administration, et le stock est à vérifier à la main.
