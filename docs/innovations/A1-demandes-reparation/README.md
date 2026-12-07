# A1 — Gestion des réparations en attente

**Statut dans le projet ReLoop : IMPLÉMENTÉ ET VÉRIFIÉ (incrément 5).**

## Carte de repérage (état du 2026-11-20, après la refonte des paquets)

| Rubrique | Contenu |
|---|---|
| Besoin métier | Structurer les demandes de réparation d'un atelier (équipement, pièce principale, jusqu'à 3 pièces complémentaires, budget) pour suivre, rapprocher et prioriser. |
| Service responsable | `repairs-service` (innovation, FastAPI, schéma PostgreSQL `repairs`) — un module, pas un service dédié à A1. |
| Fichiers et fonctions | `Backend/innovations/repairs-service/app/routers/repairs.py` (`create`, `list_`, `get`, `accept`, `reject`, `cancel`, `complete`) · `Backend/innovations/repairs-service/app/services/repair_service.py` (`create`, `detail`, `accept`, `cancel`, `complete`) · `Backend/innovations/repairs-service/app/repositories/repair_repository.py` · `Backend/innovations/repairs-service/app/schemas/repair.py` (`RepairCreate`) · migrations `db/migration/V1__repairs_schema.sql`, `V2__additional_parts.sql` |
| Contrat | OpenAPI `Backend/contracts/openapi/reloop-api.v1.yaml`, tag `repairs` ; client TypeScript `Frontend/packages/api-client`. |
| Données | `repairs.repair_requests`, `repair_proposals`, `repair_events` (append-only), `idempotency_keys`, `outbox_events` ; données de test synthétiques. |
| Droits | Création : `customer`, `sales`, `admin` ; lecture : + `logistics`, `analyst` ; clôture : `admin`, `logistics`. Un client ne voit que ses dossiers (404 sinon, `RepairService._load`). |
| Scénario de démonstration | Boutique → « Mes réparations » → demande en 3 étapes (modèle, pièces, détails) → propositions → suivi dans le back-office. |
| Preuves | `tests/integration/repairs/test_repairs.py` (14), `repairs-service/tests/unit` (79 au total), e2e client et back-office ; `docs/evidence/innovations-acceptance/A1.json`. |
| Limites | Un dossier = une pièce principale réservable ; les pièces complémentaires ne nourrissent que le plan d'achats ; pas d'extraction de fiche (A7). |


## Réalisation (preuves et limites)

- Code : `Backend/innovations/repairs-service/` (demandes, propositions expliquées, acceptation avec réservation idempotente, annulation, clôture), migration `db/migration/V1__repairs_schema.sql`.
- Contrat : `Backend/contracts/openapi/reloop-api.v1.yaml` (tag `repairs`) ; clients : `Frontend/packages/api-client`.
- Interfaces : application client `/repairs`, back-office `/repairs`.
- Vérifié : tests unitaires et d'intégration (`tests/integration/repairs`), e2e client et back-office (voir `docs/evidence/increment5-*` et `docs/evidence/inc6-e2e-final-*`).
- Limites : une demande = une pièce ; pas d'extraction de fiche (A7).

> Le reste de ce fichier reprend la fiche d'origine (spécification) ; seule cette section décrit ce qui a réellement été fait et vérifié.

## Besoin métier

Structurer les équipements bloqués et les pièces manquantes pour permettre le suivi, le rapprochement et la priorisation.

## Fonctionnalités

- Dossier avec équipement, modèle, client, propriétaire, urgence et échéance.
- Une ou plusieurs lignes : référence, quantité, état accepté et budget.
- Pièces jointes autorisées, historique des transitions et versions.
- Liste, création, détail, filtres et timeline web/mobile.

## Intégration et propriété

repairs-service FastAPI ; schéma repairs et rôle dédiés. Références clients et produits externes, vérifiées par API. Événements métier versionnés.

## Règles essentielles

- Un client ne consulte que ses dossiers ; rôles internes selon matrice.
- La réception d’une pièce ne prouve pas la fin de réparation.
- Les dates sont affichées Europe/Paris et conservées UTC.

## Vérifications à réaliser

- Création et lecture d’un dossier complet.
- Refus de lecture d’un autre client.
- Transition invalide et édition concurrente détectées.

## Relations

A3 et A5 utilisent les besoins ; A6 les interroge ; A8 exploite la demande non satisfaite.

## Scénario de démonstration

Créer deux réparations dont l’une manque de deux pièces. Filtrer par urgence et expliquer pourquoi une seule pièce reçue ne termine pas le deuxième dossier.

## Suivi à renseigner pendant le développement

- Code et migrations : chemins à compléter après création réelle.
- Contrats : chemins et versions à compléter.
- Données de test : provenance et caractère synthétique à documenter.
- Résultats : mesures réelles et limites à consigner.
- Preuves : captures/logs expurgés uniquement lorsqu’ils existent.

Lire le prompt global et les documents communs avant implémentation.

