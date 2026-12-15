# Preuves de l'alerte « panier abandonné » (ADR-039)

| Fichier | Contenu |
|---|---|
| `alerte-panier-abandonne.png` | Capture du centre d'alertes (administration) |
| `session_window_probe.py` / `session_window_probe_result.json` | Sonde Spark : une fenêtre de session avec watermark n'émet pas un panier ancien sans nouvel événement (configuration mesurée uniquement) |
| `passe-1-services-echouee.log` | **Première passe services (81 échecs sur 521, jetons masqués)** : 75 du déploiement (conteneur de migration périmé, puis cascade « connexion refusée » / 503), 6 du test de conformité (route → service absente pour `/v1/carts` et `/v1/catalog`) |
| `passe-1-data-3-echecs.log` | **Première passe data (3 échecs sur 104)** : divergence Flink / Spark sur **243 clés sur 5 717** (chiffre du journal ; « 239 » dans une version antérieure de ce tableau n'a pas de source conservée : voir `../diagnostic-20261213/README.md`) (bascule de propriété refusée) et ses conséquences |
| `passe-finale-services.log` | Passe finale services : 521 réussis, 1 échec intermittent, 10 ignorés (Stripe) |

Résultats de la passe finale data (103 réussis, 1 échec de délai) et navigateur (81 réussis) : voir ADR-039, section « Vérifié ». Le défaut produit « 422 avant 401 » de l'envoi de photo n'apparaît pas dans la première passe : le test qui le révèle était bloqué par la table de correspondance manquante ; il a été vu à la seconde passe.
