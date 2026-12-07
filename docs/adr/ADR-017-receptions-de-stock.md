# ADR-017 — Réceptions de stock : extraction, validation, exécution idempotente

Statut : accepté (2026-11-25).

## Problème
Importer des listes de réception (JSON, CSV, XLSX) sans jamais doubler un stock, sans inventer une quantité, en gardant les droits, transactions, réservations et contrôles qualité du service Stock.

## Décisions
1. **Trois étapes séparées, persistées** (`receipt_batches`, `receipt_lines`) : *extraction* (ce qui est écrit, sans interprétation), *validation* (rapprochement catalogue / entrepôts / exemplaires ; raison **précise** pour chaque ligne en attente, rejetée ou en doublon), *exécution* (écriture via l'API Stock **avec le jeton de l'utilisateur**). Un arrêt entre deux étapes ne perd ni ne double rien.
2. **Rien n'est deviné** : unité absente ou non convertible (kg, carton…), quantité décimale, produit ou entrepôt introuvable/ambigu, provenance absente → `pending`. Aucun total n'est calculé par un modèle ; le bilan (accepté / rejeté / en attente, quantités) est calculé par le code.
3. **Vendable seulement si contrôlé.** Une ligne avec numéro de série crée un *exemplaire* `PENDING_QC` (non vendable). Une ligne sans série ajoute de la quantité vendable immédiatement : valide **seulement** si le document déclare `qc_state=PASSED` (déclaration du document, tracée ; limite : ce n'est pas un contrôle fait dans le système). Sinon `pending`.
4. **Idempotence à quatre niveaux** : (a) un document = un lot (`receipt_ref` unique ; même contenu → même lot, contenu différent → 409) ; (b) réservation atomique de la ligne (`UPDATE … WHERE status IN (valid, failed)`) ; (c) clé `Idempotency-Key` stable par ligne vers le service Stock ; (d) **vérification avant tout rejeu** : mouvement portant la référence `RCPT:<doc>:<ligne>` ou exemplaire dont l'origine porte ce marqueur. Si la vérification est impossible, la ligne reste en échec **non rejouable automatiquement** (contrôle manuel du journal de stock).
5. **Échec partiel** : un refus définitif n'annule pas les lignes déjà écrites (chacune est une opération Stock indépendante) et n'arrête pas les suivantes ; un échec systémique (droits refusés, issue inconnue non vérifiable) arrête le traitement, les lignes restantes demeurent valides. Une ligne `applying` depuis plus de 60 s est reprise par vérification.
6. **Application automatique** : politique `receipt_policy` (désactivée par défaut, aucun entrepôt autorisé), modifiable par un administrateur seul : rôles, entrepôts, formats, limites par ligne / par lot / nombre de lignes. Conditions du document : tout-ou-rien ; lignes hors entrepôts ou limite par ligne : `pending`. Décision et politique en vigueur conservées (`policy_snapshot`). Depuis la conversation : extraction + validation seulement (`review_only`).
7. **Distinctions** : réception physique (ce module) ≠ intention d'achat (brouillon A9) ≠ proposition de réapprovisionnement (rapport/automatisation, jamais une quantité) ≠ ajustement d'inventaire (service Stock, tracé). Une alerte de stock bas ne passe par aucune écriture : testé (le module de rapport ne contient aucun appel d'écriture).
8. **Forme des réponses Stock** : snake_case réel (`serial_number`, `movement_type`) — une première version supposait du camelCase ; détecté par l'essai réel, corrigé, et couvert par un test qui relit le vrai journal.

## Limites
Capacité d'entrepôt dépassée → refus définitif de la ligne (`failed`, motif du service). Pas d'annulation d'un mouvement déjà fait (utiliser un ajustement tracé). XLSX : première feuille seulement.
