---
document_id: PROC-ACH-003
title: Préparation et approbation d'un achat
version: 1
roles: admin, sales, logistics, analyst
synthetic: true
---
## Brouillon
Un brouillon d'achat est calculé sous un budget donné à partir des demandes de réparation non satisfaites. Les fournisseurs sont simulés dans ce prototype : aucun engagement réel n'est pris.

## Approbation
Seul un administrateur peut approuver, et jamais le créateur du brouillon. L'approbation est liée à la version et au contenu exacts du brouillon : toute modification (lignes, montant) la rend caduque et le brouillon repasse en brouillon.

## Expiration
Un brouillon non approuvé dans les 24 heures expire.
