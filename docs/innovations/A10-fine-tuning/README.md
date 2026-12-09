# A10 — Fine-tuning ciblé et conditionnel

**Statut dans le projet ReLoop : RÉALISÉ SUR DONNÉES SYNTHÉTIQUES (2026-12-09), mesuré par des critères automatiques.**

## Carte de repérage

| Rubrique | Contenu |
|---|---|
| Besoin métier | Répondre aux questions documentaires en citant la source et en refusant quand l'information manque. |
| Service responsable | `assistant-service` (`ml/`, `app/services/rag_answer.py`). |
| Données | 466 exemples d'entraînement et 108 cas d'évaluation écrits à partir du corpus et du catalogue de démonstration. |
| Modèle | `Qwen2.5-1.5B-Instruct` + LoRA, installé dans Ollama (`reloop-rag`) ; poids hors dépôt. |
| Référence | `llama3.2` et le même Qwen non entraîné. |
| Résultats et limites | [ADR-027](../../adr/ADR-027-rag-et-fine-tuning.md). |
| Preuves | `docs/evidence/rag-finetuning-20261209.json`, `test_rag.py`, `scripts/acceptance_a6_a10.py`. |

## Réalisation

La demande vient de l'utilisateur. Le modèle apprend une manière de répondre, pas les faits : ceux-ci viennent de la recherche documentaire.
Pas de registre de modèles, pas de réentraînement automatique, aucune donnée réelle.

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

