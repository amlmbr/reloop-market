# A4 — Résultats de l'évaluation hors ligne (données SYNTHÉTIQUES)

Graines : [1, 2, 3, 4, 5] · événements de test par graine ≈ 140.4 · découpage temporel : semaines 1–16 apprentissage, 17–24 test.

> Le générateur favorise la compatibilité, signal exploité par V1 : ces chiffres valident la chaîne et l'éligibilité, **pas** une performance réelle.

| Requête | Méthode | K | Precision@K | Recall@K | NDCG@K |
|---|---|---|---|---|---|
| repair | popularite_seule | 3 | 0.1359 ± 0.0293 | 0.4076 ± 0.0877 | 0.2986 ± 0.0669 |
| repair | popularite_seule | 5 | 0.1101 ± 0.0162 | 0.5505 ± 0.081 | 0.357 ± 0.0649 |
| repair | popularite_seule | 10 | 0.0774 ± 0.0049 | 0.7738 ± 0.0489 | 0.4291 ± 0.055 |
| repair | popularite+eligibilite | 3 | 0.2565 ± 0.011 | 0.7695 ± 0.033 | 0.6224 ± 0.0454 |
| repair | popularite+eligibilite | 5 | 0.1865 ± 0.0039 | 0.9325 ± 0.0194 | 0.6899 ± 0.0401 |
| repair | popularite+eligibilite | 10 | 0.0998 ± 0.0003 | 0.9985 ± 0.0031 | 0.7117 ± 0.0371 |
| repair | V1_regles | 3 | 0.265 ± 0.0195 | 0.7951 ± 0.0585 | 0.6373 ± 0.0721 |
| repair | V1_regles | 5 | 0.1862 ± 0.0068 | 0.931 ± 0.034 | 0.6935 ± 0.0636 |
| repair | V1_regles | 10 | 0.0998 ± 0.0003 | 0.9985 ± 0.0031 | 0.7163 ± 0.0526 |
| workshop | popularite_seule | 3 | 0.265 ± 0.0457 | 0.3961 ± 0.0802 | 0.3533 ± 0.0587 |
| workshop | popularite_seule | 5 | 0.2214 ± 0.0277 | 0.5304 ± 0.0667 | 0.4129 ± 0.0509 |
| workshop | popularite_seule | 10 | 0.1639 ± 0.0165 | 0.7638 ± 0.0419 | 0.5077 ± 0.0411 |
| workshop | V1_regles | 3 | 0.3788 ± 0.033 | 0.5367 ± 0.0681 | 0.4999 ± 0.0691 |
| workshop | V1_regles | 5 | 0.2969 ± 0.0217 | 0.7089 ± 0.0541 | 0.5695 ± 0.0622 |
| workshop | V1_regles | 10 | 0.187 ± 0.0231 | 0.8559 ± 0.0258 | 0.6316 ± 0.0479 |

| Méthode (requête repair, top 5) | Taux de violation d'éligibilité | Couverture des pièces éligibles |
|---|---|---|
| popularite_seule | 0.6724 | 0.1588 |
| popularite+eligibilite | 0.0 | 0.7477 |
| V1_regles | 0.0 | 0.8175 |

Ateliers de test sans historique ni besoin indiqué (V1 ne recommande rien et le dit) : ≈ 1.0 par graine, exclus des métriques « workshop ».
