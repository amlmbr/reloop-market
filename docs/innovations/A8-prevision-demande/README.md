# A8 — Prévision de la demande

**Statut dans le projet ReLoop : BASELINE + LISSAGE EXPONENTIEL IMPLÉMENTÉS ET VÉRIFIÉS (MAE SEULEMENT).**

## Carte de repérage (état du 2026-11-20, après la refonte des paquets)

| Rubrique | Contenu |
|---|---|
| Besoin métier | Anticiper la demande par catégorie à partir des ventes observées et des demandes non satisfaites. |
| Service responsable | `repairs-service`. |
| Fichiers et fonctions | `Backend/innovations/repairs-service/app/services/demand_forecast.py` (`build_forecast`, `backtest`, `ses_forecast`, `forecast_category`, `mean_last`) · `Backend/innovations/repairs-service/app/routers/recommendations.py` (`GET /v1/repairs/recommendations/forecast`) · `Backend/innovations/repairs-service/app/clients/neighbours.py` (`movements`) |
| Contrat | `GET /v1/repairs/recommendations/forecast?weeks=4..26`. |
| Données | Mouvements de stock `CONSUME` (inventory-service) + demandes en attente ; historique synthétique d'environ 7 semaines. |
| Droits | `admin`, `sales`, `analyst`, `logistics`. |
| Scénario de démonstration | Page « Approvisionnements » : prévision par catégorie, erreur du lissage exponentiel comparée à la moyenne des 4 dernières semaines (rétro-test). |
| Preuves | Tests unitaires `test_purchase_plan_and_forecast.py` ; `tests/integration/repairs/test_recommendations.py` (6) ; `docs/evidence/innovations-acceptance/A8.json`. |
| Limites | Seule la MAE est calculée (pas de WAPE ni de MASE) ; **les produits désactivés sont ignorés** (le catalogue n'expose que les références actives et publiées) ; historique trop court pour une saisonnalité. |


## Réalisation (preuves et limites)

- Code : `Backend/innovations/repairs-service/app/services/demand_forecast.py` (`build_forecast`, `backtest`, lissage exponentiel comparé à la moyenne des 4 dernières semaines) ; `GET /v1/repairs/recommendations/forecast` ; page « Approvisionnements ».
- Vérifié : tests unitaires et d'intégration ; l'historique insuffisant est annoncé comme tel.
- Limites : seule la MAE est calculée ; **WAPE et MASE ne sont pas calculés**. Historique court (données de démonstration).

> Le reste de ce fichier reprend la fiche d'origine (spécification) ; seule cette section décrit ce qui a réellement été fait et vérifié.

## Besoin métier

Anticiper les besoins avec un modèle évalué, sans confondre ventes observées et demande réelle.

## Fonctionnalités

- Définir granularité, horizon, features et date de disponibilité.
- Intégrer ruptures et demandes non satisfaites.
- Comparer naïf récent/saisonnier à modèle adapté.
- Afficher version, horizon, date et incertitude quand estimée.

## Intégration et propriété

Jobs ML batch, registre d’artefacts et API de lecture des prévisions. Modèle distinct des LLM Azure/Llama. Le chat explique les résultats existants.

## Règles essentielles

- Pas de fuite temporelle.
- Zéros, demande intermittente et faible historique traités explicitement.
- Pas d’achat automatique sur la seule prévision.
- Ne pas présenter une prévision sur données synthétiques comme preuve de valeur réelle.

## Vérifications à réaliser

- Backtesting et baseline reproductibles.
- MAE, WAPE ou MASE lorsque définis.
- Cas sans historique et rupture longue.
- Données futures exclues des features.

## Relations

Utilise ventes et A1 ; informe A5/A9 ; A6 rend les prévisions compréhensibles.

## Scénario de démonstration

Afficher un horizon de demande et comparer au naïf récent, puis montrer les limites d’une référence sans historique.

## Suivi à renseigner pendant le développement

- Code et migrations : chemins à compléter après création réelle.
- Contrats : chemins et versions à compléter.
- Données de test : provenance et caractère synthétique à documenter.
- Résultats : mesures réelles et limites à consigner.
- Preuves : captures/logs expurgés uniquement lorsqu’ils existent.

Lire le prompt global et les documents communs avant implémentation.

