# A5 — Priorisation des approvisionnements

**Statut dans le projet ReLoop : PLAN SOUS BUDGET ET ALLOCATION MULTI-PIÈCES IMPLÉMENTÉS ET VÉRIFIÉS.**

## Carte de repérage (état du 2026-11-20, après la refonte des paquets)

| Rubrique | Contenu |
|---|---|
| Besoin métier | Décider quoi acheter sous un budget donné pour servir le plus de demandes en attente. |
| Service responsable | `repairs-service`. |
| Fichiers et fonctions | `Backend/innovations/repairs-service/app/services/purchase_plan.py` (`plan_purchases`, `plan_purchases_multipart`) · `Backend/innovations/repairs-service/app/services/multipart.py` (`allocate`, `evaluate`) · `Backend/innovations/repairs-service/app/routers/recommendations.py` (`GET /v1/repairs/recommendations/purchases`) · migration `V2__additional_parts.sql` |
| Contrat | `GET /v1/repairs/recommendations/purchases?budget_cents=&cost_ratio=&parts=single|multi` (budget ≤ 20 000 000 centimes). **Mode par défaut de l'API : `parts=single`** ; la page « Approvisionnements » et le brouillon A9 utilisent `multi`. |
| Données | `repairs.repair_requests` (dont `additional_categories`), catalogue, stock certifié ; coût estimé = prix catalogue × `cost_ratio` (hypothèse affichée, aucune offre fournisseur). |
| Droits | `admin`, `sales`, `analyst`, `logistics` (jamais un client). |
| Scénario de démonstration | Dossier multi-pièces (pompe + carte) : plan `multi` → un dossier n'est financé que si toutes ses pièces le sont ; stock partagé sans double attribution. |
| Preuves | Tests unitaires (allocation, plan multi-pièces) ; `tests/integration/repairs/test_multipart.py` (9) ; e2e ; `docs/evidence/innovations-acceptance/A5.json`. |
| Limites | Une référence par catégorie (la moins chère, validée de préférence) ; le rapprochement et la réservation (A3) ne portent que sur la pièce principale. |


## Réalisation (preuves et limites)

- **Plan « une pièce par dossier »** : `Backend/innovations/repairs-service/app/services/purchase_plan.py` (`plan_purchases`, sac à dos exact) — `GET /v1/repairs/recommendations/purchases` (défaut `parts=single`) ; page « Approvisionnements ».
- **Multi-pièces (branché le 2026-11-07)** :
  - *Données* : migration `V2__additional_parts.sql` — colonne `repair_requests.additional_categories` (≤ 3, sans doublon, jamais la catégorie principale, exige une catégorie principale ; contraintes **en base**).
  - *Saisie* : `POST /v1/repairs` accepte `additional_categories` (422 si incohérent) ; application client : puces « Autres pièces nécessaires » ; le détail du dossier les affiche (client et back-office).
  - *Calcul* : `app/multipart.py` (allocation exacte, stock partagé sans double attribution, offre expirée/limitée, budget) adapté par `plan_purchases_multipart` ; `GET …/purchases?parts=multi` renvoie la même forme que le plan simple + `dossiers` (FUNDED / UNFUNDED / UNCOVERABLE) ; **chaque pièce d'un dossier porte sa couverture** (`coverage` : `STOCK` = déjà couverte par un exemplaire certifié, jamais une ligne d'achat ; `PURCHASE` = à acheter ; `null` = dossier non retenu, avec `from_stock`, `to_buy`, `unit_cost_cents`), `optimal_value` et `baseline_greedy_value`. Interface : bascule « Prendre en compte les pièces complémentaires » ; saisie client refondue en 3 étapes (voir `docs/design/repairs-redesign.md`).
  - *Règle clé* : un dossier à plusieurs pièces n'est compté que si **toutes** ses pièces sont couvertes (stock partagé + achat) ; jamais financé « à moitié ».
- **Vérifié** : 8 tests unitaires de l'allocation, 11 du plan multi-pièces et de la saisie, 12 tests d'intégration sur la pile réelle (saisie, rejets 422, contrainte SQL directe, budget juste insuffisant, stock partiel, mode simple inchangé, passerelle, droits, rejeu d'idempotence), 2 e2e navigateur.
- **Limites** : la correspondance automatique (A3) et la réservation restent limitées à la **pièce principale** ; les pièces complémentaires n'alimentent que le plan d'achats. Une seule référence est retenue par catégorie (la moins chère, validée de préférence). Le budget d'un dossier est comparé au coût total de ses pièces. Coûts estimés depuis le prix catalogue : aucune API d'offres fournisseurs (donc pas d'expiration ni de quantité maximale réelles, seulement testées dans l'algorithme). **Les brouillons d'achat (A9) peuvent maintenant reprendre ce plan (`parts=multi`, 2026-11-08, voir A9) ; le mode « une pièce par dossier » reste le défaut de l'API.** Aucun solveur externe.

> Le reste de ce fichier reprend la fiche d'origine (spécification) ; seule cette section décrit ce qui a réellement été fait et vérifié.

## Besoin métier

Choisir des achats sous budget qui couvrent toutes les pièces nécessaires aux dossiers sélectionnés.

## Fonctionnalités

- Entrées : demandes, stock, réservations, offres, délais et budget.
- Allocation des quantités partagées et objectif explicite.
- Comparaison d’une baseline gloutonne avec solveur si pertinent.
- Résultat : panier proposé, dossiers, coût, hypothèses et incertitudes.

## Intégration et propriété

Module de calcul déterministe/optimisation dans decision-service ou service cohérent existant ; aucune écriture directe dans orders/inventory.

## Règles essentielles

- Un dossier à deux pièces manquantes ne compte que si les deux sont couvertes.
- Aucune unité comptée simultanément dans deux allocations impossibles.
- Devises, offres expirées et coûts inconnus explicités.

## Vérifications à réaliser

- Budget insuffisant, offre expirée et quantité limitée.
- Dossier nécessitant deux références.
- Recalcul reproductible du résultat et absence de double allocation.

## Relations

Utilise A1/A2 ; A6 et A9 appellent le calcul. A8 fournit éventuellement une entrée prévisionnelle identifiée.

## Scénario de démonstration

Préparer un achat sous budget limité et expliquer les dossiers complètement débloqués, ceux partiellement couverts et les incertitudes.

## Suivi à renseigner pendant le développement

- Code et migrations : chemins à compléter après création réelle.
- Contrats : chemins et versions à compléter.
- Données de test : provenance et caractère synthétique à documenter.
- Résultats : mesures réelles et limites à consigner.
- Preuves : captures/logs expurgés uniquement lorsqu’ils existent.

Lire le prompt global et les documents communs avant implémentation.

