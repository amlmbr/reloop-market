# catalog : catalogue de données généré

**Rôle** : génère le **catalogue de données** (quelle table, quelle source, quel responsable, quand mise à jour) à partir des tables Delta réellement présentes dans MinIO. Ce n'est pas le catalogue de produits (voir `Backend/services/catalog-service`).

```bash
.venv/Scripts/python Backend/data/catalog/gen_catalog.py
```

Le résultat est un document généré (jamais écrit à la main) : relancer le script après un changement de table. Prérequis : MinIO démarré (profil `data`).

Voir `docs/architecture/data-platform.md` et `docs/runbooks/data-platform.md`.

## Vue d'ensemble
Catalogue de données **généré** depuis les tables Delta réellement présentes : source, zone, propriétaire, fraîcheur. Il décrit le lac sans jamais diverger de lui.

