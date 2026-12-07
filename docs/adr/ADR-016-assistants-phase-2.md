# ADR-016 — Assistants phase 2 : public client, rapports, réceptions de stock, automatisations

Statut : accepté (2026-11-25). Complète [ADR-011](ADR-011-assistant-et-recommandations.md). Version restaurable de départ : `docs/evidence/phase2-20261124/00-etat-restaurable.md`.

## Contexte
L'assistant interne (A6) refusait le rôle `customer`. Il fallait un assistant pour les clients, des rapports calculés, des réceptions de stock importables et des automatisations, sans jamais laisser un modèle décider d'un droit, d'un chiffre ou d'une écriture.

## Décisions

1. **Deux publics, deux politiques, un seul service.** `assistant-service` porte deux profils (`audience` = `staff` | `customer`) : registre d'outils, consigne, routes (`/v1/customer-assistant/*`), conversations et tâches distincts. Une conversation est clé par propriétaire **et** public : le même compte ne lit jamais l'une depuis l'autre.
2. **Identité côté serveur.** Aucun outil client n'accepte un `customer_id`. Le jeton du client est rejoué vers la passerelle : les API métier appliquent le contrôle d'objet (une commande d'autrui répond 404). Les demandes sensibles (mes commandes, mes réparations, données d'autrui, navigation, aide) sont traitées **par règles**, sans modèle : résultat déterministe, non manipulable par un texte.
3. **Corpus filtré avant récupération** par rôle ; les fiches publiques `PUB-*` sont les seules lisibles d'un client.
4. **Calcul déterministe.** `reporting.py` calcule chiffres, périodes (jours civils Europe/Paris, DST), seuils et âges ; le modèle explique, il ne produit aucun chiffre. Une erreur de service ou un droit absent rend la section *indisponible* (jamais zéro). `exports.py` génère JSON, CSV, Markdown, XLSX puis **relit chaque fichier** ; un fichier non relu n'est pas proposé. PDF : non fourni (aucune génération vérifiée).
5. **Rapports** : un rapport est privé à son auteur ; les rapports d'automatisation (`schedule`/`event`) sont partagés `admin`/`analyst` seulement. Génération et envoi sont séparés : cette version n'envoie rien.
6. **Réceptions de stock** : voir [ADR-017](ADR-017-receptions-de-stock.md).
7. **Automatisations** : voir [ADR-018](ADR-018-automatisations-et-identite-de-service.md).
8. **Routeur, contexte, cache** : voir [ADR-019](ADR-019-routeur-llm-contexte-cache.md).
9. **Dépendance ajoutée** : `openpyxl==3.1.5` (besoin concret : lire/écrire de vrais classeurs XLSX, import de réception et export de rapport ; rouvert dans les tests). Aucun autre service ni paquet.

## Conséquences
- Chaque capacité a une preuve exécutable (tests unitaires sans réseau, intégration sur la pile réelle, e2e navigateur) ; voir le tableau de clôture du rapport.
- Un fournisseur ou une identité non configurés restent `NOT_CONFIGURED` : l'interface le dit.
- Limites assumées : pas d'envoi de rapport, pas de PDF, pas de test Azure réel, automatisations planifiées désactivées sans identité de service dédiée.
