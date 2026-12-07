# Phase 2 — fiches fonctionnelles

Assistant client, assistant personnel enrichi, rapports, réceptions de stock, automatisations, harnais et routeur. Décisions : [ADR-016](../../adr/ADR-016-assistants-phase-2.md) à [ADR-019](../../adr/ADR-019-routeur-llm-contexte-cache.md) ; architecture : [phase2-assistants](../../architecture/phase2-assistants.md) ; preuves et tableau de clôture : [RAPPORT](../../evidence/phase2-20261124/RAPPORT.md).

## Assistant client (front-office)
- **Entrées** : bouton flottant (connecté seulement), questions préremplies depuis le catalogue, la fiche produit et les réparations (jamais envoyées sans action du client).
- **Fait** : explique ReLoop (fiches publiques citées avec version), cherche des pièces, explique compatibilité *documentée* et informations manquantes, compare des offres (prix, disponibilité, état), lit **ses** commandes et réparations et explique les statuts, aide à préparer une demande de réparation (préremplissage, rien de soumis), ouvre des pages (routes fermées validées par le serveur, accusé du client), prépare une ligne de panier (rien de commandé).
- **Ne fait pas** : lire les données d'une autre personne, accéder à un document interne, un coût, un indicateur réservé ; inventer une compatibilité ou une certification.
- **États affichés** : analyse, consultation, validation requise, terminé, incomplet, échec, annulé.

## Assistant personnel enrichi
- Outils existants conservés ; ajoutés : `get_activity_summary` (commandes, paiements refusés, dossiers bloqués), `analyze_low_stock` (sous seuil + plan de réapprovisionnement **proposé**), `generate_report`, `get_receipt_status`, route `reports` et `receipts`.
- Liste de réception collée dans la conversation : lue par le code, extraction et validation seulement, état *validation requise*.
- Les chiffres viennent du code ; le modèle les reformule. Section indisponible ≠ zéro.

## Rapports (écran *Rapports*, API `/v1/assistant/reports*`)
Journalier (veille), hebdomadaire (7 jours civils), à la demande (période nommée ou 92 jours au plus), fuseau Europe/Paris, filtres, sources lues avec date, date de génération, sections indisponibles et cause. Exports JSON, CSV, Markdown, XLSX, **chacun relu et comparé** avant d'être proposé ; empreinte SHA-256. PDF non fourni. Génération ≠ envoi.

## Réceptions de stock (écran *Réceptions*, API `/v1/assistant/receipts*`)
Extraction → validation → exécution ; raison précise de chaque ligne ; confirmation avant écriture ; rejeu sans doublon ; politique d'application automatique (administrateur, désactivée par défaut) ; historique par ligne (auteur, date, tentatives, effet). Détails : ADR-017.

## Automatisations (carte *Automatisations* de l'écran Rapports)
Rapport journalier, rapport hebdomadaire, plan de réapprovisionnement sur stock sous seuil ; une exécution par fenêtre ; ordonnanceur seulement avec une identité de service configurée (sinon `NOT_CONFIGURED`) ; déclenchement manuel par un administrateur. Détails : ADR-018.

## Harnais et routeur
États de tâche persistés (`queued`, `running`, `awaiting_approval`, `done`, `partial`, `failed`, `cancelled`, `interrupted`), identifiants de tâche et de corrélation, limites (étapes, durée, jetons, coût estimé), reprise, annulation, journal d'appels ; routeur à fournisseurs configurables, politique de données, sonde de capacités, disjoncteurs ; contexte à budget et résumé contrôlé ; cache de réponses documentaires isolé ; préférences explicites supprimables. Détails : ADR-019.
