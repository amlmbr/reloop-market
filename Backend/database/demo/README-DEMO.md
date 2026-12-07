# Bases de démonstration ReLoop Market (PostgreSQL + MongoDB) — prêtes à l'emploi

Deux images Docker contenant **déjà** le jeu de données **synthétique** (entreprise, clients et commandes fictifs). Pas d'installation de PostgreSQL ni de MongoDB, pas de migration, pas de script d'amorçage.

> **Démonstration uniquement.** Les mots de passe ci-dessous sont **publics** : n'exposez jamais ces conteneurs hors de votre poste (les ports sont liés à `127.0.0.1`).

## Lancer
```bash
docker load -i reloop-demo-images.tar.gz          # une seule fois (si vous avez reçu le fichier)
docker compose -f compose.demo.yaml up -d
docker compose -f compose.demo.yaml ps            # attendre « healthy »
```
Arrêter : `docker compose -f compose.demo.yaml down`. Repartir d'un état neuf : `docker compose -f compose.demo.yaml down` puis `up -d` (les données sont dans l'image : tout changement est perdu à la suppression du conteneur).

## Se connecter
| Base | Hôte:port | Identifiant | Mot de passe | Chaîne de connexion |
|---|---|---|---|---|
| PostgreSQL 16 | `127.0.0.1:55433` | `postgres` | `reloop_demo` | `postgresql://postgres:reloop_demo@127.0.0.1:55433/reloop` |
| MongoDB 7 | `127.0.0.1:57018` | `reloop_demo` | `reloop_demo` | `mongodb://reloop_demo:reloop_demo@127.0.0.1:57018/reloop_catalog?authSource=admin` |

Sans client installé, via Docker :
```bash
docker compose -f compose.demo.yaml exec postgres-demo psql -U postgres -d reloop
docker compose -f compose.demo.yaml exec mongo-demo mongosh -u reloop_demo -p reloop_demo --authenticationDatabase admin reloop_catalog
```
Clients graphiques (DBeaver, pgAdmin, TablePlus, MongoDB Compass) : utilisez les paramètres du tableau.

## Contenu
| Schéma PostgreSQL | Tables principales | Contenu de démonstration |
|---|---|---|
| `orders` | `customers`, `orders`, `order_items`, `order_status_history`, `saga_instances` | 20 clients, 70 commandes (livrées, expédiées, en préparation, paiement refusé, annulées) |
| `inventory` | `warehouses`, `stock`, `reservations`, `reservation_items`, `stock_movements` (partitionnée par mois), `units`, `quality_checks`, `unit_events` | 3 entrepôts, stock de 30 références, mouvements, réservations ; exemplaires : vides |
| `payments` | `payments`, `payment_attempts` | paiements simulés (acceptés, refusés, reprises explicites) |
| `analytics` | `sales_by_minute`, `payments_by_minute`, `stock_levels`, `alerts`, `pipeline_status`, `ingest_offsets` | vides (alimentées par le pipeline Spark du projet complet) |
| `repairs` | `repair_requests`, `repair_proposals`, `repair_events` | vides |

MongoDB `reloop_catalog.catalog` : **30 produits** (pompes, cartes électroniques, moteurs, capteurs, accessoires) avec attributs par catégorie et compatibilités.

## Requêtes pour explorer
```sql
-- commandes par statut
SELECT status, count(*), sum(total_cents)/100.0 AS euros FROM orders.orders GROUP BY status ORDER BY 2 DESC;
-- taux de remplissage des entrepôts (alerte au-dessus de 90 %)
SELECT code, name, fill_rate_pct, status FROM inventory.warehouse_occupancy ORDER BY fill_rate_pct DESC;
-- références sous leur seuil de réapprovisionnement
SELECT product_id, warehouse_id, quantity_available, reorder_threshold FROM inventory.stock_availability WHERE is_low;
-- le stock égale la somme des mouvements (deltas)
SELECT s.product_id, s.warehouse_id, s.quantity_on_hand, (SELECT sum(quantity_delta) FROM inventory.stock_movements m WHERE m.product_id=s.product_id AND m.warehouse_id=s.warehouse_id) AS somme_mouvements FROM inventory.stock s LIMIT 5;
```
```javascript
// MongoDB : produits d'une catégorie, triés par prix
db.catalog.find({ category: "pump", status: "active" }, { sku: 1, name: 1, price_cents: 1 }).sort({ price_cents: 1 })
```

## Ce que ces images ne contiennent pas
Keycloak (comptes et rôles), les services applicatifs, Kafka, Spark, MinIO, les interfaces : pour le système complet, voir `docs/runbooks/quickstart.md` du dépôt.

## Reconstruire les images
`python scripts/build_demo_images.py` (depuis le dépôt) : base jetable → migrations → jeu de données synthétique → images → vérification des comptes → export. Vos bases locales et votre `.env` ne sont jamais utilisés.
