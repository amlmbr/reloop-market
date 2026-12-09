---
document_id: PUB-CMD-004
title: Commandes, paiement et statuts
version: 3
roles: customer
synthetic: true
---
## Passer une commande
Le panier contient des références et des quantités. À la validation, le serveur relit les prix, réserve les pièces puis demande le paiement. Dans la version actuelle de ReLoop, le paiement est simulé (environnement de démonstration) : aucun montant réel n'est prélevé.

## Statuts d'une commande
En cours de traitement : réservation du stock. Paiement en attente : le résultat du paiement n'est pas encore connu. Payée : la commande attend sa préparation. En préparation, expédiée, livrée : étapes suivantes. Paiement refusé : les pièces réservées sont rendues au stock et vous pouvez repasser commande. Annulation en cours : le remboursement (simulé) et la remise en stock sont en cours, ensuite la commande devient annulée. Annulée : plus aucune pièce n'est réservée pour vous.

## Rejouer une commande
Si la réponse du serveur est perdue, la même demande rejouée ne crée pas une seconde commande.

## Remises « acheté avec »
Certaines pièces sont proposées avec une remise lorsqu'elles complètent un autre achat. La remise s'applique si le produit principal (le plus cher des deux) est dans le même panier, ou si vous l'avez payé dans les 30 derniers jours (une seule fois dans ce second cas). La quantité remisée ne dépasse pas celle du produit principal. La remise affichée dans le panier est calculée par le serveur ; elle ne s'applique pas à toutes les pièces.
