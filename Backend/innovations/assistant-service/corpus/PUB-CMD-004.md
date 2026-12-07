---
document_id: PUB-CMD-004
title: Commandes, paiement et statuts
version: 1
roles: customer
synthetic: true
---
## Passer une commande
Le panier contient des références et des quantités. À la validation, le serveur relit les prix, réserve les pièces puis demande le paiement. Dans la version actuelle de ReLoop, le paiement est simulé (environnement de démonstration) : aucun montant réel n'est prélevé.

## Statuts d'une commande
En cours de traitement : réservation du stock. Paiement en attente : le résultat du paiement n'est pas encore connu. Payée : la commande attend sa préparation. En préparation, expédiée, livrée : étapes suivantes. Paiement refusé : les pièces réservées sont rendues au stock et vous pouvez repasser commande. Annulée : plus aucune pièce n'est réservée pour vous.

## Rejouer une commande
Si la réponse du serveur est perdue, la même demande rejouée ne crée pas une seconde commande.
