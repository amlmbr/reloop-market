# Roadmap et preuves

| Phase | Travaux | Condition de sortie |
|---|---|---|
| P0 | Socle existant, Keycloak, contrats et index des innovations. | Responsabilités et accès documentés ; aucun secret dans les clients. |
| P1 | A1 puis A2 puis A3. | Demande réelle, unité contrôlée, proposition expliquée, droits testés. |
| P2 | A4 baseline et A5. | Éligibilité respectée, cold start et calcul d’allocation reproductible. |
| P3 | Façade assistant, outils, mémoire, actions UI et local. | Agent local testable ; API/outils/actions avec droits et accusés. |
| P4 | Agent Foundry versionné et publication autorisée. | Endpoint réellement invoqué, identité vérifiée, fallback sans double effet. |
| P5 | A7, A9 et A8 selon données. | Extraction validée, achats approuvés simulés, prévisions comparées à baseline. |
| P6 | Personnalisation avancée et A10 si utile. | Données suffisantes et amélioration mesurée ou maintien justifié de baseline. |

## États de suivi

À concevoir ; implémenté non exécuté ; testé ; bloqué ; livré. Mettre une date et une preuve pour chaque statut. Ne pas confondre « configuration écrite » et « ressource déployée ».

## Démonstration intégrée

1. Créer une réparation nécessitant deux références.
2. Recevoir et contrôler un exemplaire.
3. Obtenir une proposition compatible et expliquée.
4. Demander à l’assistant la liste pertinente et les sources.
5. Ouvrir le dossier par une action UI autorisée.
6. Calculer une proposition d’achat couvrant toutes les pièces.
7. Préremplir puis montrer le brouillon.
8. Refuser ou approuver selon rôle et version.
9. Simuler une indisponibilité Azure, afficher le démarrage local puis la réponse.
10. Vérifier qu’aucune réservation ou approbation n’est rejouée.

## Mesures à collecter

- Métier : durée de recherche, dossiers réellement débloqués, erreurs d’allocation.
- A3/A4 : précision, rappel, couverture, NDCG et contraintes.
- Assistant : réponses correctes et sourcées, refus d’accès, latence, coûts connus.
- Résilience : délai de bascule, cold start, reprise et nombre de doubles effets.
- UI : action proposée, acceptée/exécutée/échouée avec accusé.
- Extraction/prévision : résultats par champ et backtesting.

Les seuils sont fixés avant essais et adaptés au matériel. Les données synthétiques démontrent le fonctionnement, pas une rentabilité ou une performance en production.

