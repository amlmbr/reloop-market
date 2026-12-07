# A3 — Rapprochement des besoins et du stock

**Statut dans le projet ReLoop : IMPLÉMENTÉ ET VÉRIFIÉ (incrément 5, surveillance incrément 6).**

## Carte de repérage (état du 2026-11-20, après la refonte des paquets)

| Rubrique | Contenu |
|---|---|
| Besoin métier | Signaler qu'une pièce certifiée répond à une demande en attente, sans réserver à la place de l'utilisateur. |
| Service responsable | `repairs-service` (module de rapprochement + surveillance périodique). |
| Fichiers et fonctions | `Backend/innovations/repairs-service/app/services/matching.py` (`match`, `best_unit`, `normalize`) · `Backend/innovations/repairs-service/app/services/repair_service.py` (`run_matching`, `rematch_waiting`) · `Backend/innovations/repairs-service/app/core/watcher.py` (`auto_match_loop`, toutes les 30 s) |
| Contrat | `POST /v1/repairs/{id}/match` ; événement `repair.matched` ; proposition = barème public + motifs d'exclusion. |
| Données | `repairs.repair_proposals` (rang, score, explication), `match_report` du dossier ; le stock reste la propriété d'inventory-service. |
| Droits | Relance : propriétaire du dossier (`customer`), `sales`, `admin` ; `logistics` et `analyst` en lecture seule (`RepairService._decider`). |
| Scénario de démonstration | Rendre disponible un exemplaire compatible : la demande passe d'elle-même à « propositions disponibles » ; rien n'est réservé tant que l'utilisateur n'accepte pas. |
| Preuves | `repairs-service/tests/unit/test_matching_and_api.py`, `test_watcher.py` ; `tests/integration/repairs` ; `docs/evidence/innovations-acceptance/A3.json`. |
| Limites | Compatibilité par égalité de modèle normalisé (aucune correspondance approchante). **Chaque relance écrit un nouvel événement `repair.matched` (identifiant d'événement différent) : le producteur ne déduplique pas ses republications** ; la surveillance, elle, ne relance que lorsqu'une proposition existe. |


## Réalisation (preuves et limites)

- Code : `Backend/innovations/repairs-service/app/services/matching.py` (règles déterministes, barème visible, candidats écartés avec motif) et `app/watcher.py` (relance automatique des dossiers en attente).
- Vérifié : tests unitaires `tests/unit/test_matching_and_api.py`, `test_watcher.py` ; intégration `tests/integration/repairs`.
- Limites : compatibilité par égalité de modèle normalisé ; aucune correspondance approchante inventée.

> Le reste de ce fichier reprend la fiche d'origine (spécification) ; seule cette section décrit ce qui a réellement été fait et vérifié.

## Besoin métier

Avertir qu’une pièce disponible répond à une demande de réparation sans déclencher une réservation non souhaitée.

## Fonctionnalités

- Déclenchement par disponibilité ou modification de demande.
- Filtres référence/compatibilité validée, quantité, état, prix et délai.
- Résultat explicable avec versions, date et données manquantes.
- Notification et ouverture du dossier correspondant.

## Intégration et propriété

Module de matching associé à repairs-service/worker ; événements Kafka et API Stock. Persist match_id et justification, pas une copie autoritaire du stock.

## Règles essentielles

- Similarité textuelle ≠ preuve de compatibilité.
- Une proposition n’est pas une réservation.
- Revérifier la disponibilité au moment de l’engagement.

## Vérifications à réaliser

- Cas exact, compatible validé, incompatible et quantité insuffisante.
- Même event_id sans notification dupliquée.
- Absence de visibilité sur une demande non autorisée.

## Relations

Utilise A1/A2 ; ses résultats alimentent A4 et sont consultables par A6.

## Scénario de démonstration

Rendre disponible une pompe correspondant à R-024 ; afficher les critères satisfaits et ouvrir le dossier depuis l’alerte.

## Suivi à renseigner pendant le développement

- Code et migrations : chemins à compléter après création réelle.
- Contrats : chemins et versions à compléter.
- Données de test : provenance et caractère synthétique à documenter.
- Résultats : mesures réelles et limites à consigner.
- Preuves : captures/logs expurgés uniquement lorsqu’ils existent.

Lire le prompt global et les documents communs avant implémentation.

