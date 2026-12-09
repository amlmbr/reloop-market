# ADR-026 — « Souvent acheté avec » : modèle appris sur des paniers, remise calculée par orders-service

Date : 2026-12-08 · Statut : accepté et appliqué (demandé par l'utilisateur)

## Contexte
Quand un client achète une pièce, la boutique doit en proposer une autre, liée, avec une remise. L'utilisateur demande un vrai modèle entraîné,
pas seulement des règles. La démonstration ne compte que 70 commandes : beaucoup trop peu pour apprendre quoi que ce soit.

## Décision
**Modèle** (`Backend/services/repairs-service/ml/`)
- Un vecteur par produit, appris par descente de gradient sur des paniers (skip-gram avec échantillonnage négatif, « item2vec »).
- Entraîné sur **4 000 paniers SIMULÉS** (`simulate_baskets.py`, hypothèses écrites dans le fichier). Aucune donnée de client réel.
- Découpage chronologique 70 / 15 / 15 : réglages choisis sur la validation, mesure sur des paniers jamais vus.
- Fichier versionné `app/resources/basket_model.json` (15 Ko), lu sans bibliothèque supplémentaire dans le service.
- Le modèle **classe** seulement. La compatibilité (même modèle d'équipement) et le stock sont vérifiés avant.

**Mesure sur le jeu de test** (973 cas : un produit du panier est caché, revient-il dans les 5 premières propositions ?)

| Méthode | Retrouvé dans les 5 | NDCG@5 |
|---|---|---|
| Modèle appris | 0,850 | 0,649 |
| Simple comptage « achetés ensemble » | 0,848 | 0,636 |
| Produits les plus vendus | 0,250 | 0,143 |
| Hasard | 0,111 | 0,067 |

Le modèle fait **à peine mieux que le comptage** : sur ces données simulées et un catalogue de 50 références, l'écart n'est pas significatif.
Ces chiffres mesurent la capacité à retrouver les habitudes du simulateur, pas le comportement de vrais acheteurs.

**Remise** (`orders-service`, migration V2)
- Les paires viennent du modèle et sont publiées par un administrateur : `PUT /v1/offers`, script `scripts/publish_offers.py` (10 % par défaut,
  30 % au maximum). Une publication remplace la précédente.
- Le prix est calculé **uniquement par le serveur** : même fonction pour le devis (`GET /v1/offers/quote`) et pour la commande.
  Chaque ligne garde le prix catalogue et la remise appliquée.
- La remise vaut si le produit principal est dans le même panier, ou s'il a été payé par ce client dans les 30 derniers jours
  (une fois : un produit déjà commandé sur la période n'est plus remisé de cette façon).
- Le produit principal doit être le plus cher des deux, et la quantité remisée ne dépasse pas la sienne.

## Alternatives écartées
- **Calculer la remise dans l'interface** : le client pourrait la modifier.
- **Comptage seul, sans modèle** : presque aussi bon ici ; le modèle a été demandé et peut généraliser à des paires jamais vues ensemble. À réévaluer sur de vraies données.
- **Réseau profond ou service séparé** : inutile pour 50 références.
- **numpy dans le service** : inutile pour quelques produits scalaires.

## Limites
- Données simulées : à réentraîner sur de vrais paniers (`train_basket_model.py --baskets fichier.json`) avant tout usage commercial.
- Entraînement et publication des offres lancés à la main ; pas d'apprentissage continu, pas de test A/B, aucun effet sur les ventes mesuré.
- Deux commandes envoyées exactement au même instant pourraient toutes deux profiter de la remise « après achat ».
- Un produit ajouté après l'entraînement est **estimé** (voir ci-dessous) ; sans aucune pièce connue pour le même équipement, il n'est ni proposé ni déclencheur.

## Produit ajouté après l'entraînement (complément du 2026-12-08)
- Sans réentraîner : son vecteur est la moyenne des pièces connues de même catégorie partageant un équipement (à défaut, partageant un équipement).
  La proposition est marquée « estimée » dans l'API et dans la boutique. C'est une approximation, non mesurée.
- Réentraînement à la demande : `python scripts/retrain_recommendations.py` lit le catalogue publié et les commandes payées, les complète par des
  paniers simulés sur ce catalogue, met le modèle en service et republie les remises. Il n'est pas déclenché automatiquement.
- Essai du 2026-12-08 sans mise en service (47 produits, 35 paniers réels de démonstration + 4 000 simulés) : modèle 0,858 de produits retrouvés
  dans les 5 premiers (NDCG@5 0,667), comptage 0,867 (0,657). Le comptage fait ici jeu égal.

Preuves : `Backend/services/repairs-service/tests/unit/test_basket_recommendations.py`, `OfferPricingTest.java`,
`tests/integration/services/test_offers.py` (pile réelle : devis, commande, paiement, après achat).
