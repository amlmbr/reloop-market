# A9 — Agent de préparation et validation des achats

**Statut dans le projet ReLoop : BROUILLONS D'ACHAT AVEC APPROBATION IMPLÉMENTÉS ET VÉRIFIÉS ; FOURNISSEURS SIMULÉS.**

## Carte de repérage (état du 2026-11-20, après la refonte des paquets)

| Rubrique | Contenu |
|---|---|
| Besoin métier | Préparer un brouillon d'achat, le faire valider par une autre personne, puis l'exécuter de façon simulée. |
| Service responsable | `assistant-service` (A9) ; le calcul vient de `repairs-service` (A5). |
| Fichiers et fonctions | `Backend/innovations/assistant-service/app/services/proposals.py` (rôles, empreinte, couverture) · `Backend/innovations/assistant-service/app/routers/proposals.py` (`create_proposal`, `submit`, `approve`, `reject`, `edit`, `execute_proposal`) · `Backend/innovations/assistant-service/app/repositories/assistant_repository.py` (`transition`, `execute_proposal`) · outil `prepare_purchase_proposal` |
| Contrat | OpenAPI tag `assistant`, `/v1/assistant/proposals*` (`Idempotency-Key` de 8 caractères minimum ; `budget_eur` ≤ 200 000). |
| Données | `assistant.purchase_proposals` (version + empreinte du contenu), `proposal_events` (append-only). |
| Droits | Création et modification : `admin`, `sales`, `logistics` ; **approbation et exécution : `admin` seulement, et jamais le créateur du brouillon** (séparation vérifiable). |
| Scénario de démonstration | « Approvisionnements » : créer un brouillon (`parts=multi`), le soumettre, l'approuver avec un autre compte, exécuter (rejeu idempotent). |
| Preuves | `tests/integration/assistant/test_proposals.py` (4), `test_multipart_proposals.py` (7), unitaires `test_multipart_procurement.py` (18) ; `docs/evidence/innovations-acceptance/A9.json`. |
| Limites | Fournisseurs **simulés** (aucun message ni paiement réel) ; le brouillon porte sur tous les dossiers en attente, pas sur un dossier choisi ; un brouillon est refusé à la soumission s'il ne couvre plus toutes les pièces d'un dossier. |


## Réalisation (preuves et limites)

- Code : `Backend/innovations/assistant-service/app/services/proposals.py`, table `assistant.purchase_proposals` (+ journal `proposal_events`), endpoints `/v1/assistant/proposals/*`, outil `prepare_purchase_proposal`, interface « Approvisionnements ».
- Cycle : DRAFT → PENDING_APPROVAL → APPROVED → EXECUTING → COMPLETED ; REJECTED ; EXPIRED (évaluée à la lecture). L'état FAILED existe au schéma mais l'exécution simulée ne peut pas échouer : jamais produit.
- Garde-fous vérifiés : approbation liée à la version ET à l'empreinte du contenu ; le créateur ne peut pas approuver ; seul un administrateur approuve/exécute ; exécution idempotente ; aucune écriture sans approbation ; fournisseur `SIMULATED` (aucun message ni paiement réel).
- Vérifié : tests unitaires, 4 tests d'intégration (cycle complet, rôles, empreinte périmée, rejet) et e2e navigateur.

- **Brouillon multi-pièces (2026-11-08)** : `POST /v1/assistant/proposals` accepte `parts` (`single` = défaut, contenu inchangé ; `multi` = plan A5 `parts=multi`). Le brouillon reprend les **achats du plan** (dossier, référence, quantité, coût unitaire estimé), annote chaque ligne par la catégorie de pièce qu'elle couvre (`covers.part_category`), liste dans `coverage` toutes les pièces de chaque dossier retenu (`STOCK` ou `PURCHASE`) et dans `already_covered` les dossiers entièrement couverts par le stock ; une pièce déjà en stock n'est **jamais** une ligne d'achat. Tout est dans l'empreinte. Retirer la ligne d'une pièce à acheter marque le dossier `INCOMPLETE` et `submit` répond **409 `INCOMPLETE_COVERAGE`**. Cycle d'approbation, expiration et rejeu idempotent inchangés (vérifiés en multi : `tests/integration/assistant/test_multipart_proposals.py`). Avant correctif, le moteur complémentaire était perdu **à l'appel du plan** (`prepare_purchase_proposal` n'envoyait pas `parts`), ni dans la canonisation ni en base : preuve `docs/evidence/innovations-acceptance/a5-a9-link-before.json` / `-after.json`.
- **Limite restante** : le brouillon porte sur **tous** les dossiers en attente de la base (pas sur un dossier choisi) ; l'exécution reste simulée.

> Le reste de ce fichier reprend la fiche d'origine (spécification) ; seule cette section décrit ce qui a réellement été fait et vérifié.

## Besoin métier

Réduire la préparation d’approvisionnement en conservant une décision humaine sur les engagements.

## Fonctionnalités

- Lecture des besoins et offres autorisées.
- Appel A5 pour calcul et comparaison.
- Création du brouillon, ouverture de sa page et présentation du récapitulatif.
- Approbation serveur versionnée, exécution exacte et audit.

## Intégration et propriété

Workflow orchestré par assistant-service/Foundry, calcul par service métier et persistance des propositions/actions. Fournisseurs simulés dans la démonstration.

## Règles essentielles

- DRAFT, PENDING_APPROVAL, APPROVED, REJECTED, EXECUTING, COMPLETED, FAILED, EXPIRED.
- Modifier fournisseur/montant/lignes invalide l’approbation.
- Retry/fallback ne provoque pas un second envoi.
- Pas de communication externe ou paiement réel dans les tests.

## Vérifications à réaliser

- Brouillon, refus, approbation et expiration.
- Rôle insuffisant et modification après validation.
- Timeout d’exécution avec réconciliation.
- Provider changé pendant une action sans double effet.

## Relations

Orchestre A1/A5/A6 et éventuellement A8 ; réutilise les API transactionnelles existantes.

## Scénario de démonstration

Préparer une proposition, l’ouvrir, refuser une première version puis approuver une version inchangée avec le bon rôle dans le simulateur.

## Suivi à renseigner pendant le développement

- Code et migrations : chemins à compléter après création réelle.
- Contrats : chemins et versions à compléter.
- Données de test : provenance et caractère synthétique à documenter.
- Résultats : mesures réelles et limites à consigner.
- Preuves : captures/logs expurgés uniquement lorsqu’ils existent.

Lire le prompt global et les documents communs avant implémentation.

