# A4 — Recommandation hybride et personnalisée

**Statut dans le projet ReLoop : V1 CONTENU + RÈGLES IMPLÉMENTÉE ET VÉRIFIÉE ; « SOUVENT ACHETÉ AVEC » (MODÈLE APPRIS SUR DES PANIERS SIMULÉS) VÉRIFIÉ ;
AUCUNE V2 ÉVALUÉE SUR DE VRAIES DONNÉES.**

## « Souvent acheté avec » et remise (2026-12-08)

Un vecteur par produit, appris sur 4 000 paniers **simulés**, classe des produits compatibles et en stock ; orders-service applique la remise publiée.
Décision, mesures et limites : [ADR-026](../../adr/ADR-026-recommandation-achats-et-remises.md). Sur le jeu de test simulé, le modèle fait à peine mieux
qu'un simple comptage (0,850 contre 0,848 de produits retrouvés dans les 5 premiers).

```bash
python Backend/services/repairs-service/ml/train_basket_model.py    # réentraîner (numpy)
python scripts/publish_offers.py                                        # publier les remises (--clear pour les retirer)
python scripts/retrain_recommendations.py                                # après ajout de produits : réentraîner et remettre en service
```

## Carte de repérage (état du 2026-11-20, après la refonte des paquets)

| Rubrique | Contenu |
|---|---|
| Besoin métier | Proposer des pièces pertinentes pour un atelier, avec raisons, sans prétendre à un algorithme propriétaire. |
| Service responsable | `repairs-service` (V1 règles + caractéristiques). |
| Fichiers et fonctions | `Backend/services/repairs-service/app/services/part_recommendations.py` (`recommend`, `check_eligibility`, `history_need`, `popularity_signal`, `diversify`) · `Backend/services/repairs-service/app/services/recommendation_service.py` (`recommendations`) · `Backend/services/repairs-service/app/routers/recommendations.py` (`GET /v1/recommendations`) |
| Contrat | `GET /v1/recommendations?context=repair|workshop|similar` → `PartRecommendations` (`score`, `reason_codes`, `reasons`, `model_version`, `excluded`, `basis`). |
| Données | Lecture seule : catalogue (GraphQL), exemplaires certifiés (inventory), historique du demandeur et propositions acceptées (`repairs`) ; aucun événement de navigation. |
| Droits | Tous les rôles lecteurs, **clients compris sur leurs propres données** ; un dossier d'autrui est introuvable (404). |
| Scénario de démonstration | Boutique, rail « Pour votre atelier » ; fiche d'un dossier : « Pourquoi cette pièce ? » avec motifs et pièces écartées. |
| Preuves | 18 tests unitaires (éligibilité, 0 violation sur 200 besoins aléatoires, démarrage à froid), 8 d'intégration, `evaluation.md` (hors ligne **synthétique**). |
| Limites | Pas de V2 collaborative, aucun historique réel de navigation ; l'évaluation simulée ne prouve aucune performance en production. |


## Réalisation (preuves et limites)

- Code : `Backend/services/repairs-service/app/services/part_recommendations.py` (fonctions pures), `RecommendationService.recommendations`, endpoint `GET /v1/recommendations` (route passerelle ajoutée), rail « Pour votre atelier » dans l'application client.
- Contrat : `PartRecommendations` (`product_id`, `score`, `reason_codes`, `reasons`, `model_version`, `generated_at`, `excluded`, `basis`).
- Vérifié : 18 tests unitaires (éligibilité, violation nulle sur 200 besoins aléatoires, démarrage à froid, diversité, déterminisme), 8 tests d'intégration sur le catalogue et le stock réels, 1 e2e client, évaluation hors ligne SYNTHÉTIQUE (`evidence/eval_offline_synthetique.md`).
- Limites : pas d'événements d'impression/clic/panier/favori collectés ; aucune V2 collaborative (historique trop mince) ; l'évaluation est simulée et ne prouve aucune performance réelle. Voir `evaluation.md`.

> Le reste de ce fichier reprend la fiche d'origine (spécification) ; seule cette section décrit ce qui a réellement été fait et vérifié.

## Besoin métier

Créer des suggestions pertinentes pour les réparateurs, inspirées des usages des plateformes connues sans revendiquer leur algorithme propriétaire.

## Fonctionnalités

- Rails : Pour votre atelier, Pour vos réparations, Similaires compatibles.
- Éligibilité stricte puis candidats, classement, diversité et explication.
- V1 contenu/règles ; V2 collaboratif avec historique suffisant ; hybridation évaluée ensuite.
- Événements impression, consultation, recherche, favori, panier, achat et retour.

## Intégration et propriété

recommendation-service FastAPI ; pipeline de features et modèle versionné. Sorties product_id, score, raisons, version, date et contexte. Le score n’est pas une probabilité de compatibilité.

## Règles essentielles

- Incompatibilité éliminatoire pour une pièce de remplacement.
- Cold start par contenu et besoins explicites.
- Pas de fuite temporelle, ni prétendu apprentissage significatif à partir des seules fixtures.
- Explications LLM fondées sur des raisons calculées.

## Vérifications à réaliser

- Taux de violation d’éligibilité nul dans les cas de test.
- Baseline popularité/contenu et split temporel.
- Precision@K, Recall@K, NDCG@K et couverture, avec définition de pertinence.

## Relations

Utilise A1/A2/A3 ; A6 explique les résultats ; A8 peut informer l’approvisionnement mais ne doit pas modifier une compatibilité.

## Scénario de démonstration

Comparer les propositions de deux ateliers avec besoins différents ; expliquer un résultat et montrer le rejet d’une pièce incompatible.

## Suivi à renseigner pendant le développement

- Code et migrations : chemins à compléter après création réelle.
- Contrats : chemins et versions à compléter.
- Données de test : provenance et caractère synthétique à documenter.
- Résultats : mesures réelles et limites à consigner.
- Preuves : captures/logs expurgés uniquement lorsqu’ils existent.

Lire le prompt global et les documents communs avant implémentation.

