# Runbook — bases de données (PostgreSQL, MongoDB)

Prérequis : Docker Desktop démarré, Python 3.12.

## Démarrer depuis zéro
```bash
python scripts/setup.py                                   # génère .env (secrets aléatoires locaux, non versionnés)
docker compose --profile core up -d                       # postgres, mongo, bootstrap, Flyway, grants, init Mongo, keycloak, catalog-service
python -m venv .venv
.venv/Scripts/python -m pip install -r Backend/data/database/requirements.txt   # sous Linux/macOS : .venv/bin/python
.venv/Scripts/python Backend/data/database/seeds/seed.py               # jeu SYNTHÉTIQUE déterministe, relançable
```
Si `pip` échoue avec `CERTIFICATE_VERIFY_FAILED` (proxy/intermédiaire TLS) : exporter le magasin de certificats du système en PEM
et utiliser `pip install --cert <fichier.pem> ...`. Ne pas utiliser `--trusted-host`.

Ordre exécuté par Compose : `postgres` → `db-bootstrap` (superuser, idempotent) → `flyway-orders|inventory|payments`
(rôle propriétaire de chaque schéma) → `db-grants` ; en parallèle `mongo` → `mongo-init`.

## Vérifier
```bash
.venv/Scripts/python -m pytest tests/integration/db -q        # 107 tests sur les vrais moteurs
.venv/Scripts/python scripts/backup_restore_check.py          # sauvegarde + restauration isolée + empreintes
.venv/Scripts/python scripts/explain_demo.py                  # EXPLAIN avant/après (tables jetables)
.venv/Scripts/python scripts/gen_data_dictionary.py           # régénère docs/architecture/data-dictionary.md
```

## Se connecter (hôte local uniquement, 127.0.0.1)
Ports : PostgreSQL `55432`, MongoDB `57017` (modifiables dans `.env`). Les mots de passe sont dans `.env`.
Un service utilise **toujours** son rôle `*_svc` ; le superuser ne sert qu'au bootstrap et aux vérifications.

## Migrations
Les fichiers `V<n>__*.sql` sont dans `Backend/services/<service>/src/main/resources/db/migration/` (même fichiers que ceux que les services
Spring exécuteront). Ne jamais modifier un fichier déjà appliqué : ajouter `V2__…`.
```bash
docker compose --profile core run --rm --no-deps flyway-orders    # rejoue : « Schema is up to date »
```

## Partitions de `inventory.stock_movements`
Partitions mensuelles août 2026 → juin 2027 + `stock_movements_default`. Créer le mois suivant (en tant que `inventory_owner`) :
```sql
SELECT inventory.ensure_stock_movement_partition(DATE '2027-07-01');
```
Si des lignes existent déjà dans la partition par défaut pour ce mois, les déplacer avant de créer la partition.
Archiver un mois : `ALTER TABLE inventory.stock_movements DETACH PARTITION inventory.stock_movements_y2026m09;`.

## Sauvegarde / restauration manuelles
`scripts/backup_restore_check.py` fait le cycle complet et prouve la restauration. Les sauvegardes (`backups/`, ignorées par Git)
contiennent des données et des rôles : ne pas les partager. Procédure de restauration sur une nouvelle instance :
1. `psql -f globals.sql` (rôles, sans mots de passe → les redéfinir avec `scripts/setup.py` + bootstrap) ;
2. `pg_restore --create -d postgres reloop.dump` ;
3. `mongorestore --archive=mongo.archive.gz --gzip`.

## Réinitialisation destructive (développement uniquement)
`python scripts/reset_dev.py --yes-destroy-dev-data` supprime les **volumes** Compose (toutes les données locales).
Aucune autre commande du dépôt n'efface de données.

## Rotation des mots de passe
`python scripts/setup.py --force` régénère `.env`, mais les volumes existants gardent les anciens mots de passe PostgreSQL/Mongo.
Pour les appliquer : relancer `docker compose --profile core up db-bootstrap mongo-init` (les `ALTER ROLE` / `updateUser`
sont idempotents), ou réinitialiser le développement.
