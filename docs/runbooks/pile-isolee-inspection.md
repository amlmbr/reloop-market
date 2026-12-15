# Pile isolée pour l'inspection des requêtes (préparée, NON lancée)

But : mesurer, sur des données volumineuses et sans toucher à la pile de travail (`reloop-market`), le nombre de requêtes SQL, les plans (`EXPLAIN`) et les risques N+1 des services Java, **avant** (images de référence JdbcClient) et **après** (images JPA). Liste des requêtes et des cas d'usage : [inspection-requetes-critiques.md](../architecture/inspection-requetes-critiques.md). Rien de ce qui suit n'a été exécuté : le poste ne doit pas porter deux charges lourdes ensemble ; lancer seulement quand la pile `reloop-market` est inutilisée et que les passes de validation sont terminées.

## 1. Ce qui rend la pile isolée
* **Nom de projet `reloop-iso`** : volumes (`reloop-iso_pgdata`, `_mongodata`, `_kafkadata`…), réseau (`reloop-iso_default`) et conteneurs (`reloop-iso-<service>-1`) propres. `docker compose -p reloop-iso down -v` ne supprime que ces volumes ; la pile `reloop-market` n'est jamais nommée.
* **`docker-compose.iso.yml`** (fichier de surcharge du dépôt) : décale uniquement les ports publiés — PostgreSQL 45432, MongoDB 47017, Keycloak 28080, catalogue 28004, stock 28002, paiement 28003, commandes 28001 — et permet de choisir l'image Java (`ISO_ORDERS_IMAGE`, `ISO_STOCK_IMAGE`, `ISO_PAYMENT_IMAGE`). Validé en lecture seule par `docker compose … config` (les ports se résolvent sans conflit avec 8001-8004, 55432, 57017, 18080).
* **`.env.iso`** (non versionné, jamais affiché) : copie de `.env` avec `POSTGRES_PORT=45432`, `MONGO_PORT=47017`, `KEYCLOAK_PORT=28080`, `KEYCLOAK_PUBLIC_URL=http://localhost:28080` (l'émetteur des jetons doit être celui que les services attendent), et les ports `ISO_*`. Génération sans rien imprimer : `python -c "import re,pathlib; s=pathlib.Path('.env').read_text(); [...]"` (remplacer les clés ci-dessus).

## 2. Services à démarrer (sous-ensemble minimal, pas de Kafka ni de Spark)
`postgres`, `db-bootstrap`, `flyway-orders`, `flyway-inventory`, `flyway-payments`, `db-grants`, `mongo`, `mongo-init`, `keycloak`, `catalog-service`, `grpc-certs`, `stock-service`, `payment-service`, `orders-service`. Les migrations sont appliquées par les jobs Flyway habituels sur une base vide : **base neuve**. Commande type (project `reloop-iso`, jamais `reloop-market`) :
`docker compose -p reloop-iso -f docker-compose.yml -f docker-compose.iso.yml --env-file .env.iso --profile core up -d <services>`.

## 3. Jeux de données
1. `Backend/data/database/seeds/seed.py` (déterministe, relançable) pour la base de départ (70 commandes) ; 2. un gonfleur à écrire pour l'inspection (hors dépôt de production) : ≥ 50 000 commandes avec lignes et historique, ≥ 500 000 mouvements de stock répartis sur les partitions mensuelles, ≥ 5 000 livraisons, ≥ 2 000 exemplaires ; `ANALYZE` après chargement.

## 4. Protocole de mesure (une configuration à la fois)
| Étape | Image Java | Relevés |
|---|---|---|
| Référence | `reloop-backup-{orders,stock,payment}-service:pre-jpa-2eb6999` (JdbcClient) | `log_statement='all'` sur PostgreSQL pendant un script d'appels HTTP fixe (mêmes jetons, mêmes identifiants), puis comptage des instructions par cas d'usage ; `EXPLAIN (ANALYZE, BUFFERS)` des requêtes de liste |
| JPA | `reloop-*-service:dev` construites depuis la révision validée | idem, + `hibernate.generate_statistics` (`-Dspring.jpa.properties.hibernate.generate_statistics=true`) pour le détail par entité |
| Comparaison | — | tableau par cas d'usage (instructions, durée, lignes lues), plans identiques ou non, N+1 (0 `SELECT … FROM customers` pendant une liste de commandes, etc.) |

Les appels sont faits avec un petit script (hors suites de tests : les suites `tests/integration/*` visent les ports 8001-8003 en dur et ne servent pas ici). Arrêt : `docker compose -p reloop-iso … down -v`, puis vérification que `docker volume ls` ne contient plus `reloop-iso_*` et que la pile `reloop-market` n'a pas bougé.

## 5. Garde-fous
Ne pas lancer pendant une passe sur la pile de travail ; ne pas lancer deux configurations en même temps ; capot ouvert et chargeur branché ; en cas de veille ou d'arrêt, ne pas enchaîner : chercher la cause d'abord. Aucun réglage d'alimentation n'est modifié par ces opérations.
