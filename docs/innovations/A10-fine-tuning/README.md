# A10 — Fine-tuning ciblé et conditionnel

**Statut dans le projet ReLoop : NON DÉVELOPPÉ — DÉCISION ASSUMÉE.**

## Carte de repérage (état du 2026-11-20, après la refonte des paquets)

| Rubrique | Contenu |
|---|---|
| Besoin métier | Adapter un modèle seulement si une tâche spécialisée le justifie et qu'une baseline ne suffit pas. |
| Service responsable | Aucun (non développé, décision assumée). |
| Fichiers et fonctions | Aucun : aucun script d'entraînement, aucun jeu de données versionné, aucun registre de modèles (recherche automatisée dans `scripts/acceptance_a6_a10.py`). |
| Contrat | Aucun (`GET /v1/models` répond 404). |
| Données | Aucune donnée réelle étiquetée ; des fixtures synthétiques ne justifieraient pas un entraînement. |
| Droits | Sans objet. |
| Scénario de démonstration | Aucun : expliquer pourquoi l'éligibilité (A4) et les garde-fous (A6) font l'essentiel du gain. |
| Preuves | `docs/evidence/innovations-acceptance/A10.json`. |
| Limites | Prérequis : fixer la tâche et le critère de réussite, constituer un jeu validé, mesurer la baseline sur un jeu de test indépendant. |


## Réalisation (preuves et limites)

- Aucun fine-tuning. Raison : le prompt demande de n'y recourir que si les références/baselines sont insuffisantes ; les mesures disponibles ne le démontrent pas (A4 : l'éligibilité fait l'essentiel du gain ; A6 : les défauts du modèle local relèvent de garde-fous et non d'un manque de connaissance du domaine).
- Un fine-tuning supposerait un jeu de données réel et étiqueté, absent ici ; il ne serait pas défendable sur des fixtures.

> Le reste de ce fichier reprend la fiche d'origine (spécification) ; seule cette section décrit ce qui a réellement été fait et vérifié.

## Besoin métier

Évaluer une adaptation seulement lorsqu’une tâche spécialisée justifie l’effort et qu’une baseline ne suffit pas.

## Fonctionnalités

- Choisir classification de demandes ou extraction spécialisée.
- Jeu d’exemples validés, droits de réutilisation et déduplication.
- Splits entraînement/validation/test sans fuite.
- Registre modèle, paramètres, coût/temps, résultats et rollback.

## Intégration et propriété

Expérimentation séparée et reproductible. Vérifier support Azure réel ou ressources/licence locale. Aucun entraînement automatique sur les chats bruts.

## Règles essentielles

- Pas de fine-tuning comme mémoire de stock ou de prix.
- Pas d’amélioration annoncée sans test indépendant.
- La tâche et le critère de réussite sont fixés avant l’expérience.
- Conserver la baseline si elle suffit.

## Vérifications à réaliser

- Baseline et dataset versionnés.
- Évaluation indépendante reproductible.
- Erreurs, coûts et ressources présentés.
- Procédure de retour au modèle précédent.

## Relations

Peut améliorer A1 ou A7 si utile ; ne conditionne ni Foundry, ni RAG, ni A4.

## Scénario de démonstration

Présenter une hypothèse, les données nécessaires, une baseline et le statut réel. Une expérimentation non effectuée reste explicitement non effectuée.

## Suivi à renseigner pendant le développement

- Code et migrations : chemins à compléter après création réelle.
- Contrats : chemins et versions à compléter.
- Données de test : provenance et caractère synthétique à documenter.
- Résultats : mesures réelles et limites à consigner.
- Preuves : captures/logs expurgés uniquement lorsqu’ils existent.

Lire le prompt global et les documents communs avant implémentation.

