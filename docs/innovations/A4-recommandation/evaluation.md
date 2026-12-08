# A4 — Évaluation des recommandations de pièces

## Ce qui a été mesuré, et comment

| Niveau | Quoi | Où | Résultat |
|---|---|---|---|
| Unitaire | éligibilité d'abord, incompatibilité éliminatoire, budget et catégorie éliminatoires, popularité bornée, démarrage à froid, diversité, déterminisme, bornes de `limit` | `Backend/innovations/repairs-service/tests/unit/test_part_recommendations.py` (18 tests) | passent |
| Propriété | taux de violation d'éligibilité sur 200 besoins aléatoires (modèle, catégorie, budget, popularité piégée) | même fichier | **0 violation** |
| Intégration | catalogue GraphQL et stock réels, droits (anonyme 401, dossier d'un autre client 404), démarrage à froid, historique, similaires, entrées invalides | `tests/integration/repairs/test_part_recommendations.py` (8 tests) | passent |
| E2E | rail « Pour votre atelier » dans l'application client | `tests/e2e/specs/customer-repairs.spec.ts` | voir `docs/evidence/` |
| Hors ligne | découpage temporel, Precision/Recall/NDCG@K, couverture, taux de violation | `Backend/innovations/repairs-service/eval/eval_recommendations.py` → `evidence/eval_offline_synthetique.md` | ci-dessous |

## Définition de la pertinence

Requête **repair** : (atelier, semaine de test, modèle) → est pertinent le produit effectivement acquis (proposition acceptée) pour cette requête dans la fenêtre de test.
Requête **workshop** : (atelier) à la coupure → sont pertinents tous les produits acquis par l'atelier pendant la fenêtre de test ; l'entrée est l'historique d'apprentissage seul (semaines 1–16), la fenêtre de test couvre les semaines 17–24. Aucune fuite temporelle : la popularité et l'historique sont calculés avant la coupure.

## Résultats (5 graines, moyenne ± écart type — données SYNTHÉTIQUES)

| Requête | Méthode | P@5 | R@5 | NDCG@5 |
|---|---|---|---|---|
| repair | popularité seule | 0,110 | 0,551 | 0,357 |
| repair | popularité + éligibilité | 0,187 | 0,933 | 0,690 |
| repair | **V1 règles** | 0,186 | 0,931 | 0,694 |
| workshop | popularité seule | 0,221 | 0,530 | 0,413 |
| workshop | **V1 règles** | 0,297 | 0,709 | 0,570 |

Taux de violation d'éligibilité (top 5, requête repair) : popularité seule **0,67** ; popularité + éligibilité **0** ; V1 **0**. Couverture des pièces éligibles : 0,16 / 0,75 / 0,82.

## Lecture honnête

- **Le gain principal vient de l'éligibilité**, pas du score : « popularité + éligibilité » et « V1 » sont indiscernables en requête repair (écarts bien inférieurs à l'écart type). V1 ne démontre un avantage net que dans la requête workshop, où l'historique pondéré par récence apporte une information que la popularité n'a pas.
- **Les données sont simulées** et le générateur choisit les achats selon la compatibilité — le signal que V1 exploite. Ces chiffres valident la chaîne et l'absence de violation ; ils **ne prouvent aucune performance réelle** et ne justifient aucun apprentissage collaboratif.
- La popularité piégée (produits non publiés) montre pourquoi l'éligibilité doit précéder le classement : sans elle, 2 pièces sur 3 du haut de liste étaient inutilisables dans la simulation.

## Non évalué

Événements d'impression, clic, panier, favori et retour (non collectés) ; V2 collaborative ; hybridation ; explication par modèle de langage (les raisons sont des codes calculés, affichés tels quels) ; mesure de latence et de coût (non pertinente à cette échelle) ; test A/B ou retour d'usage réel.

## Relancer

```bash
python Backend/innovations/repairs-service/eval/eval_recommendations.py --seeds 5 --out docs/innovations/A4-recommandation/evidence/eval_offline_synthetique.json
```
