# ADR-004 — Adaptations des schémas de référence

**Statut** : acceptée — **Exigence** : DOC-V1-07 (« vous pouvez adapter les schémas mais expliquez vos choix dans un ADR »)

Les documents fournissent les schémas de référence de l'exemple *Market* (PostgreSQL orders/inventory/payments/auth, MongoDB catalog).
ReLoop les respecte dans leur esprit (un schéma et un rôle par service, pas de FK interservices, centimes, `product_id` partagé) et
les adapte comme suit.

| # | Référence | ReLoop | Pourquoi |
|---|---|---|---|
| 1 | `serial` / `integer` pour ids et montants | `BIGINT` identity ; montants `BIGINT` en centimes + `currency` | dépassement d'entier évité ; devise explicite |
| 2 | `stock(product_id, warehouse_id, quantity)` | `quantity_on_hand`, `quantity_reserved`, `reorder_threshold`, CHECK `reserved ≤ on_hand` ; **disponible = vue dérivée** | réserver sans double réservation ; une seule vérité sur le disponible |
| 3 | pas de réservation | `reservations`, `reservation_items`, `stock_movements`, états `ACTIVE/CONFIRMED/CONSUMED/RELEASED/EXPIRED` | Saga rejouable ; une réservation confirmée ne peut pas être libérée deux fois |
| 4 | taux de remplissage = stock ÷ capacité | occupation = Σ `quantity_on_hand` (pièces physiques, **réservées incluses**) ÷ `capacity_units` ; trigger de capacité | cohérence d'unité ; une pièce réservée est encore dans l'entrepôt jusqu'à l'expédition |
| 5 | `orders(status text)` | CHECK des 10 statuts + table `order_status_transitions` + trigger + `order_status_history` | transitions contrôlées par la base ; historique pour les KPI sans double comptage |
| 6 | — | `saga_instances`, `idempotency_keys`, `outbox_events` dans chaque service concerné | Saga persistante, idempotence, publication fiable d'événements |
| 7 | `payments(order_id, amount_cents, status)` | + `payment_attempts`, `provider = SIMULATED`, index unique « un seul succès » | timeout ≠ refus ; une répétition technique ne crée pas de tentative métier |
| 8 | `customers(name, email)` | `company_name`, contact, adresse, `is_synthetic`, `auth_issuer/auth_subject` optionnels | clients professionnels ; association Keycloak sans FK |
| 9 | schéma `auth` (users/roles/user_roles + `password_hash`) | **supprimé** → Keycloak (voir [ADR-003](ADR-keycloak-identity.md)) | pas de second référentiel d'identité |
| 10 | MongoDB : champs `_id, product_id, name, category, price_cents, status, tags, description, attributes, indexed_at` | + `sku` unique, `lifecycle`, `published_at`, `archived_at`, `images`, `documents`, `compatibility`, `condition`, `version`, `is_synthetic` ; validateur par catégorie | SKU, cycle de vie, politique de suppression, compatibilité validée, concurrence optimiste |
| 11 | partitionnement : « commandes par date » | partitionnement mensuel de **`inventory.stock_movements`** ; `orders.orders` non partitionnée | partitionner `orders` obligerait à inclure la date dans la clé primaire, ce qui casserait la clé simple référencée par `order_items` ; le journal de mouvements est append-only, volumineux et interrogé par période |
| 12 | un seul compteur implicite | compteur Mongo `counters.product_id` (`$inc`, `$max` au seed) | pas de `max()+1` ; aucun identifiant réutilisé |

## Choix d'implémentation notables
- **Une seule définition des tables** : les migrations Flyway vivent dans les services Java (`Backend/services/*/src/main/resources/db/migration`).
  Le bootstrap (`Backend/data/database/postgres/bootstrap`) ne crée que bases, rôles, schémas, privilèges. À l'incrément 1, Compose exécute Flyway
  (image officielle) sur ces mêmes fichiers ; les services Spring les réutiliseront tels quels.
- **Privilèges** : `*_svc` reçoit `SELECT/INSERT/UPDATE` par défaut ; `DELETE` uniquement sur `idempotency_keys` et `outbox_events`
  (`02-post-migrate-grants.sql`). Aucun service n'utilise le superutilisateur.
- **`reservations.expires_at`** : toute réservation `ACTIVE` expire (durée de 30 min dans le jeu de données ; à rendre configurable
  dans inventory-service). La réservation a lieu à la **validation de la commande**, pas à l'ajout au panier.

## Limites connues
- `orders.total_cents = Σ lignes` n'est pas imposé par une contrainte (calculé côté serveur et **vérifié par test** sur les seeds).
- La partition `DEFAULT` évite de refuser un mouvement hors plage, mais un mois non créé y accumulerait des lignes : voir
  `docs/runbooks/databases.md` (création des partitions futures).
