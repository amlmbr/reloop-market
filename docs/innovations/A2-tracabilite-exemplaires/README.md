# A2 — Traçabilité des exemplaires

**Statut dans le projet ReLoop : IMPLÉMENTÉ ET VÉRIFIÉ (incrément 5).**

## Carte de repérage (état du 2026-11-20, après la refonte des paquets)

| Rubrique | Contenu |
|---|---|
| Besoin métier | Relier une pièce vendue ou posée à un exemplaire contrôlé, avec son historique, et fiabiliser sa disponibilité. |
| Service responsable | `inventory-service` (Java, schéma PostgreSQL `inventory`). |
| Fichiers et fonctions | `Backend/services/inventory-service/src/main/java/com/reloop/inventory/` : `controllers/UnitController` · `Backend/services/UnitService` (`receive`, `qualityCheck`, `reserve`, `release`, `install`) · `repo/UnitRepository` · `mapper/UnitMapper` · migration `V2__units_traceability.sql` |
| Contrat | OpenAPI, routes `/v1/inventory/units*` ; événements `unit.received`, `unit.quality_checked`, `unit.reserved`, `unit.released`, `unit.installed`. |
| Données | `inventory.units`, `quality_checks`, `unit_events` (historique append-only) ; la réservation d'un exemplaire est une réservation ordinaire (`repair_id`). |
| Droits | Réception et contrôle : `admin`, `logistics` ; réservation et libération : `admin`, `service_account` ; installation : + `logistics` ; lecture : rôles de stock (`sec/RouteRules`). |
| Scénario de démonstration | Réceptionner une pompe (PENDING_QC) → contrôle PASS avec grade → IN_STOCK ; un contrôle FAIL la rend impossible à réserver. |
| Preuves | `tests/integration/repairs/test_units.py` (10), `tests/integration/services/test_inventory_service.py` (30), `docs/evidence/innovations-acceptance/A2.json`. |
| Limites | Une commande ne désigne pas d'exemplaire (ADR-010) ; seules les réparations réservent des exemplaires. |


## Réalisation (preuves et limites)

- Code : exemplaires, contrôles qualité, mouvements et installation dans `Backend/services/inventory-service/` ; lien exemplaire ↔ équipement posé à la clôture d'une réparation.
- Vérifié : `tests/integration/repairs/test_units.py`, e2e back-office (traçabilité jusqu'à l'équipement).
- Limites : voir `docs/requirements-matrix.md` (aucune capacité au-delà de celles listées ici n'est revendiquée).

> Le reste de ce fichier reprend la fiche d'origine (spécification) ; seule cette section décrit ce qui a réellement été fait et vérifié.

## Besoin métier

Relier une vente à un exemplaire contrôlé et à son historique, tout en fiabilisant sa disponibilité.

## Fonctionnalités

- Unités physiques : identifiant, provenance, numéro de série facultatif, état et localisation.
- Contrôles avec résultat, date, auteur et preuve.
- États commerciaux distincts des états physiques.
- Historique des mouvements et réservations.

## Intégration et propriété

inventory-service Spring Boot ; migrations inventory.units et inventory.quality_checks. Définir la source de vérité et la réconciliation avec stock/réservations.

## Règles essentielles

- Une unité en quarantaine ou non contrôlée n’est pas vendable.
- Pas de double réservation ; confirmations et libérations idempotentes.
- Les modifications de contrôle sont tracées.

## Vérifications à réaliser

- Réception, contrôle positif et disponibilité.
- Contrôle négatif empêchant une vente.
- Deux réservations concurrentes du même exemplaire : une seule réussit.

## Relations

A3/A4 filtrent sur l’éligibilité ; A6 retrouve les preuves ; A7 peut assister la saisie documentaire.

## Scénario de démonstration

Réceptionner une pompe, la mettre en attente de contrôle puis la rendre disponible après validation. Observer chaque changement.

## Suivi à renseigner pendant le développement

- Code et migrations : chemins à compléter après création réelle.
- Contrats : chemins et versions à compléter.
- Données de test : provenance et caractère synthétique à documenter.
- Résultats : mesures réelles et limites à consigner.
- Preuves : captures/logs expurgés uniquement lorsqu’ils existent.

Lire le prompt global et les documents communs avant implémentation.

