# streaming : Spark (flux, batch, instantané, saturation)

**Rôle** : tout le calcul Spark de la plateforme. Une seule image (`reloop-spark-streaming:4.0.5`) sert le flux continu et les jobs à la demande.

| Fichier | Rôle |
|---|---|
| `pipeline.py` | **flux continu** (Structured Streaming) : Kafka → `raw` → `staging` (qualité, quarantaine) → `curated` (Delta, dédoublonné) → agrégats et alertes dans PostgreSQL (`analytics`), dont les alertes de stock, de paiement, de commandes et de **saturation d'entrepôt** |
| `batch.py` | job **batch** : rapproche les ventes par minute du flux avec le recalcul complet depuis `curated` (écart expliqué par les événements tardifs) et **consolide la vue de stock provisoire** ; `CONSOLIDATE_APPLY=true` corrige (insertion et mise à jour, jamais de suppression) |
| `snapshot.py` | job batch d'**instantané** : niveau de départ de chaque clé jusqu'aux offsets de coupure Kafka, pour démarrer Flink juste (ADR-034) |
| `saturation.py` | règle pure de saturation : `occupé × 100 > capacité × 90`, en entiers (ADR-036) |
| `cart_abandonment.py` | règle pure « panier abandonné » (ADR-039) : dernier panier non vide d'un client, ≥ 30 min, sans commande ensuite ; évaluée toutes les 30 s par le fil `cart-watch` de `pipeline.py` |
| `pseudonym.py` | pseudonymisation du lac (ADR-015) : les données personnelles ne sont jamais écrites en clair |
| `warmup.py` | préchauffage de Spark |

## Garanties
Lecture Kafka au moins une fois + écritures idempotentes = effet exactement une fois. Les tables Delta sont compactées (`OPTIMIZE`) pour garder la latence basse.

## Lancer et tester
```bash
docker compose --profile core --profile data up -d spark-streaming                       # flux continu (interface http://localhost:14040)
docker compose --profile core --profile data --profile batch run --rm spark-batch         # consolidation et rapprochement
docker compose --profile core --profile data --profile batch run --rm spark-snapshot      # instantané pour Flink
cd Backend/data/streaming && ../../../.venv/Scripts/python -m pytest tests -q            # tests unitaires purs (sans Spark)
.venv/Scripts/python -m pytest tests/integration/data -q -p no:cacheprovider           # pile réelle
```
Après une modification de ces fichiers, reconstruire **l'image du flux** : `docker compose --profile core --profile data build spark-streaming` (les jobs batch réutilisent cette image).

Voir ADR-007, ADR-015, ADR-034, ADR-036, `docs/architecture/data-platform.md`.
