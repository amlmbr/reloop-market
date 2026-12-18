# Backend/data/database/ : bases PostgreSQL et MongoDB

```
postgres/bootstrap/   bases, rôles, schémas et privilèges (JAMAIS de tables : elles viennent des migrations Flyway de chaque service)
mongodb/              init-catalog.js : validateur par catégorie et index de la collection `catalog`
seeds/                dataset.py (données synthétiques, graine fixe) + seed.py (relançable : un seul chargement, jamais de doublon)
demo/                 images Docker PostgreSQL + MongoDB déjà remplies (docker load / compose), README-DEMO.md
common.py             connexions et aides partagées par les scripts et les tests
requirements.txt      dépendances Python des scripts, des seeds et des tests d'intégration
```

Modèle de données et dictionnaire : `docs/architecture/data-model.md`, `data-dictionary.md` (généré). Sauvegarde et restauration : `scripts/backup_restore_check.py`.
Charger la base dans VOS bases locales : `scripts/load_local_databases.py`.

## Vue d'ensemble
Amorçage des bases : **PostgreSQL** (rôles propriétaires et d'exécution séparés par service, schémas `orders`, `inventory`, `payments`, `repairs`, `assistant`, `analytics`) et **MongoDB** (validateur de schéma du catalogue). Jeu de données de démonstration **synthétique et déterministe** (graine fixe) : catalogue, clients, commandes, mouvements de stock, livreurs, abonnements d'alerte et **annuaire de réparateurs partenaires** (entreprises fictives, sans certification inventée). Rejouable sans doublon.

