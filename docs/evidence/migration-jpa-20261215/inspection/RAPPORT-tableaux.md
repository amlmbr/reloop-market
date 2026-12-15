# Mesures reference-jdbcclient (avant) et jpa-4416498 (après)

* **avant** — configuration `reference-jdbcclient`, 2026-12-15T22:21:04+00:00, 5 passes mesurées après 2 d'échauffement ; images : orders `reloop-backup-orders-service:pre-jpa-2eb6999 sha256:8268b7b1159550a0594f0faa432a599f1a803737b4e76c468353cab08612154e` ; stock `reloop-backup-stock-service:pre-jpa-2eb6999 sha256:346ed24910743b0100dd4e011ef46bb60b0bdb2064f9c31d78d5c26ad64cf950` ; payment `reloop-backup-payment-service:pre-jpa-2eb6999 sha256:ce720ee4f9cbbabf16b1f565b7c5cdb16a0088d2805c229219ad60f8867b54f8`
* **après** — configuration `jpa-4416498`, 2026-12-15T22:08:43+00:00, 5 passes mesurées après 2 d'échauffement ; images : orders `reloop-orders-service:dev sha256:a3011df17a2abd4fce2d5c2cf08287486892cd796c4431cdb608b1c4b125b40f` ; stock `reloop-stock-service:dev sha256:efda23a7354eda1e5401c5c55a8eeb567e54a84924a398e5373c46bfaa750e2f` ; payment `reloop-payment-service:dev sha256:d42b70d8ef18816a64f0ae11efe27d5f7822ecb5da09b18bf4ddbe061d75298c`
* Volumes après chaque mesure (identiques : même cliché, mêmes écritures) : avant {'orders.orders': 60077, 'orders.order_items': 144643, 'orders.shipments': 49865, 'payments.payments': 54979, 'inventory.stock_movements': 500435, 'inventory.reservations': 60081, 'inventory.units': 5007} — après {'orders.orders': 60077, 'orders.order_items': 144643, 'orders.shipments': 49865, 'payments.payments': 54979, 'inventory.stock_movements': 500435, 'inventory.reservations': 60081, 'inventory.units': 5007}

## 1. Instructions SQL, transactions, verrous, répétitions (médiane de 5 passes ; « tx » = transactions explicites BEGIN…COMMIT)

| Parcours | SQL avant | SQL après | tx avant | tx après | durée SQL cumulée avant → après (ms) | transaction la plus longue avant → après (ms) | verrou conservé avant → après (ms) | instruction répétée avant → après |
|---|---|---|---|---|---|---|---|---|
| liste des commandes, 1re page (personnel) | 2 | 3 | 0 | 1 | 3.33 → 3.94 | 0 → 25 | 0 → 0 | 1 → 1 |
| liste des commandes, page profonde 2000 (personnel) | 2 | 4 | 0 | 1 | 99.28 → 26.34 | 0 → 38 | 0 → 0 | 1 → 1 |
| liste des commandes filtrée statut PAID, tri total | 2 | 3 | 0 | 1 | 5.46 → 7.97 | 0 → 21 | 0 → 0 | 1 → 1 |
| liste des commandes du plus gros client (rôle client) | 3 | 4 | 0 | 1 | 0.9 → 2.13 | 0 → 19 | 0 → 0 | 1 → 1 |
| détail d'une commande livrée (saga, envoi, suivi) | 6 | 6 | 0 | 1 | 0.2 → 0.25 | 0 → 11 | 0 → 0 | 1 → 1 |
| liste des livraisons, 1re page + compteurs | 3 | 4 | 0 | 1 | 91.82 → 132.85 | 0 → 151 | 0 → 0 | 1 → 1 |
| liste des livraisons : état READY + recherche texte | 3 | 4 | 0 | 1 | 28.01 → 42.52 | 0 → 57 | 0 → 0 | 1 → 1 |
| détail d'une livraison | 6 | 7 | 0 | 1 | 0.19 → 0.27 | 0 → 10 | 0 → 0 | 1 → 1 |
| liste des livreurs (60) avec charge | 65 | 1 | 0 | 1 | 2.79 → 5.3 | 0 → 8 | 0 → 0 | 64 → 1 |
| liste des clients, recherche | 2 | 2 | 0 | 1 | 7.97 → 6.31 | 0 → 12 | 0 → 0 | 2 → 1 |
| devis avec remises (historique d'achat du client) | 4 | 4 | 0 | 2 | 22.23 → 19.95 | 0 → 30 | 0 → 0 | 1 → 1 |
| stock : page de 100 lignes | 2 | 1 | 0 | 1 | 0.15 → 0.12 | 0 → 9 | 0 → 0 | 1 → 1 |
| mouvements : 1re page (500 000 lignes) | 2 | 2 | 0 | 1 | 25.32 → 22.86 | 0 → 32 | 0 → 0 | 1 → 1 |
| mouvements : page profonde 5000 | 3 | 2 | 0 | 1 | 182.72 → 179.83 | 0 → 187 | 0 → 0 | 2 → 2 |
| mouvements d'une référence | 2 | 2 | 0 | 1 | 5.34 → 4.39 | 0 → 10 | 0 → 0 | 1 → 1 |
| réservations d'une commande | 3 | 2 | 0 | 1 | 0.15 → 0.07 | 0 → 6 | 0 → 0 | 1 → 2 |
| réservations ACTIVE/CONFIRMED (liste de 200) | 401 | 3 | 0 | 1 | 17.06 → 14.49 | 0 → 42 | 0 → 0 | 200 → 1 |
| exemplaires IN_STOCK, 1re page | 2 | 2 | 0 | 1 | 1.82 → 2.48 | 0 → 7 | 0 → 0 | 1 → 1 |
| disponibilité de 10 références | 1 | 1 | 0 | 1 | 0.07 → 0.04 | 0 → 1 | 0 → 0 | 1 → 1 |
| création de commande (réservation + paiement + confirmation, saga complète) | 66 | 65 | 9 | 12 | 17.91 → 16.56 | 21 → 58 | 17 → 49 | 5 → 5 |
| annulation d'une commande payée (remboursement + libération) | 44 | 43 | 4 | 5 | 5.42 → 3.72 | 17 → 19 | 11 → 18 | 4 → 4 |
| réservation de stock (1 ligne) | 12 | 13 | 1 | 1 | 2.24 → 2.69 | 15 → 34 | 11 → 27 | 2 → 2 |
| libération d'une réservation | 9 | 9 | 1 | 1 | 1.19 → 0.74 | 15 → 15 | 0 → 0 | 2 → 2 |
| réception d'un exemplaire | 4 | 4 | 1 | 1 | 1.01 → 0.7 | 8 → 9 | 0 → 0 | 1 → 1 |
| contrôle qualité réussi (entrée au stock) | 13 | 14 | 1 | 1 | 1.41 → 1.63 | 14 → 26 | 13 → 26 | 2 → 2 |
| création d'un livreur | 3 | 2 | 0 | 1 | 0.3 → 0.17 | 0 → 6 | 0 → 0 | 1 → 1 |
| affectation d'une livraison (verrou livraison + livreur) | 12 | 12 | 1 | 1 | 2.07 → 1.39 | 9 → 14 | 9 → 13 | 2 → 2 |

## 2. Durée HTTP médiane (indicative : poste partagé, 5 passes ; dispersion = min–max des passes non conservée, voir les JSON)

| Parcours | HTTP avant (ms) | HTTP après (ms) |
|---|---|---|
| liste des commandes, 1re page (personnel) | 32.9 | 52.3 |
| liste des commandes, page profonde 2000 (personnel) | 121.7 | 60 |
| liste des commandes filtrée statut PAID, tri total | 28.9 | 42.7 |
| liste des commandes du plus gros client (rôle client) | 25.5 | 42.6 |
| détail d'une commande livrée (saga, envoi, suivi) | 23.1 | 26 |
| liste des livraisons, 1re page + compteurs | 115.8 | 174.6 |
| liste des livraisons : état READY + recherche texte | 54.7 | 77.6 |
| détail d'une livraison | 22 | 29.8 |
| liste des livreurs (60) avec charge | 75.8 | 26.7 |
| liste des clients, recherche | 34.5 | 34.2 |
| devis avec remises (historique d'achat du client) | 79.5 | 86.1 |
| stock : page de 100 lignes | 37.1 | 35.2 |
| mouvements : 1re page (500 000 lignes) | 56.6 | 52.4 |
| mouvements : page profonde 5000 | 211.4 | 207 |
| mouvements d'une référence | 36 | 30.3 |
| réservations d'une commande | 36.4 | 27.5 |
| réservations ACTIVE/CONFIRMED (liste de 200) | 211.7 | 73.5 |
| exemplaires IN_STOCK, 1re page | 29.9 | 32.6 |
| disponibilité de 10 références | 22.5 | 19.9 |
| création de commande (réservation + paiement + confirmation, saga complète) | 228.6 | 302.9 |
| annulation d'une commande payée (remboursement + libération) | 134.8 | 143.2 |
| réservation de stock (1 ligne) | 52.9 | 55.5 |
| libération d'une réservation | 54 | 40.3 |
| réception d'un exemplaire | 34.7 | 28.6 |
| contrôle qualité réussi (entrée au stock) | 43.6 | 54.4 |
| création d'un livreur | 31.7 | 27.7 |
| affectation d'une livraison (verrou livraison + livreur) | 43.4 | 48.9 |

## 3. Plans EXPLAIN (ANALYZE, BUFFERS) des lectures critiques (jusqu'à 6 requêtes par parcours, les plus lentes d'abord ; « avant » = SQL écrit à la main, « après » = SQL de Hibernate)

| Parcours | côté | requête (début) | exécution (ms) | Seq Scan |
|---|---|---|---|---|
| liste des commandes, 1re page (personnel) | avant | `SELECT count(*) FROM orders WHERE 1=1` | 5.811 | orders |
| liste des commandes, 1re page (personnel) | avant | `SELECT id, customer_id, status, total_cents, currency, created_at, updated_at, (` | 0.338 |  |
| liste des commandes, 1re page (personnel) | après | `select count(o1_0.id) from orders o1_0` | 9.164 | orders |
| liste des commandes, 1re page (personnel) | après | `select s1_0.order_id,s1_0.ticket_number from shipments s1_0 where s1_0.order_id ` | 0.242 |  |
| liste des commandes, 1re page (personnel) | après | `select o1_0.id,o1_0.created_at,o1_0.currency,o1_0.customer_id,o1_0.status,o1_0.t` | 0.108 |  |
| liste des commandes, page profonde 2000 (perso | avant | `SELECT id, customer_id, status, total_cents, currency, created_at, updated_at, (` | 126.543 |  |
| liste des commandes, page profonde 2000 (perso | avant | `SELECT count(*) FROM orders WHERE 1=1` | 6.557 | orders |
| liste des commandes, page profonde 2000 (perso | après | `select o1_0.id,o1_0.created_at,o1_0.currency,o1_0.customer_id,o1_0.status,o1_0.t` | 35.026 |  |
| liste des commandes, page profonde 2000 (perso | après | `select count(o1_0.id) from orders o1_0` | 7.684 | orders |
| liste des commandes, page profonde 2000 (perso | après | `select s1_0.order_id,s1_0.ticket_number from shipments s1_0 where s1_0.order_id ` | 0.227 |  |
| liste des commandes filtrée statut PAID, tri t | avant | `SELECT id, customer_id, status, total_cents, currency, created_at, updated_at, (` | 9.085 |  |
| liste des commandes filtrée statut PAID, tri t | avant | `SELECT count(*) FROM orders WHERE 1=1 AND status = $1` | 2.433 |  |
| liste des commandes filtrée statut PAID, tri t | après | `select o1_0.id,o1_0.created_at,o1_0.currency,o1_0.customer_id,o1_0.status,o1_0.t` | 7.397 |  |
| liste des commandes filtrée statut PAID, tri t | après | `select count(o1_0.id) from orders o1_0 where o1_0.status=$1` | 3.135 |  |
| liste des commandes filtrée statut PAID, tri t | après | `select s1_0.order_id,s1_0.ticket_number from shipments s1_0 where s1_0.order_id ` | 0.184 |  |
| liste des commandes du plus gros client (rôle  | avant | `SELECT count(*) FROM orders WHERE 1=1 AND customer_id = $1` | 0.874 |  |
| liste des commandes du plus gros client (rôle  | avant | `SELECT id, customer_id, status, total_cents, currency, created_at, updated_at, (` | 0.719 |  |
| liste des commandes du plus gros client (rôle  | avant | `SELECT id FROM customers WHERE auth_issuer = $1 AND auth_subject = $2` | 0.043 |  |
| liste des commandes du plus gros client (rôle  | après | `select count(o1_0.id) from orders o1_0 where o1_0.customer_id=$1` | 4.39 |  |
| liste des commandes du plus gros client (rôle  | après | `select s1_0.order_id,s1_0.ticket_number from shipments s1_0 where s1_0.order_id ` | 0.244 |  |
| liste des commandes du plus gros client (rôle  | après | `select o1_0.id,o1_0.created_at,o1_0.currency,o1_0.customer_id,o1_0.status,o1_0.t` | 0.105 |  |
| liste des commandes du plus gros client (rôle  | après | `select c1_0.id from customers c1_0 where c1_0.auth_issuer=$1 and c1_0.auth_subje` | 0.165 |  |
| détail d'une commande livrée (saga, envoi, sui | avant | `SELECT from_status, to_status, changed_at FROM order_status_history WHERE order_` | 0.107 |  |
| détail d'une commande livrée (saga, envoi, sui | avant | `SELECT id, customer_id, status, total_cents, currency, created_at, updated_at, (` | 0.058 |  |
| détail d'une commande livrée (saga, envoi, sui | avant | `SELECT e.event_type, e.occurred_at, e.details->>'kind' FROM shipment_events e JO` | 0.114 |  |
| détail d'une commande livrée (saga, envoi, sui | avant | `SELECT product_id, product_sku, product_name, quantity, unit_price_cents, line_t` | 0.026 |  |
| détail d'une commande livrée (saga, envoi, sui | avant | `SELECT state, next_action, last_error, attempt_count, reservation_id, payment_id` | 0.022 |  |
| détail d'une commande livrée (saga, envoi, sui | avant | `SELECT order_id, ticket_number, carrier, status, issued_at, picked_up_at, delive` | 0.015 |  |
| détail d'une commande livrée (saga, envoi, sui | après | `select o1_0.id,o1_0.customer_id,o1_0.status,o1_0.total_cents,o1_0.currency,o1_0.` | 0.095 |  |
| détail d'une commande livrée (saga, envoi, sui | après | `select osh1_0.from_status,osh1_0.to_status,osh1_0.changed_at from order_status_h` | 0.065 |  |
| détail d'une commande livrée (saga, envoi, sui | après | `select si1_0.id,si1_0.order_id,si1_0.state,si1_0.steps_completed,si1_0.reservati` | 0.053 |  |
| détail d'une commande livrée (saga, envoi, sui | après | `select se1_0.id,se1_0.actor,se1_0.actor_role,se1_0.courier_id,se1_0.details,se1_` | 0.104 |  |
| détail d'une commande livrée (saga, envoi, sui | après | `select oi1_0.product_id,oi1_0.product_sku,oi1_0.product_name,oi1_0.quantity,oi1_` | 0.053 |  |
| détail d'une commande livrée (saga, envoi, sui | après | `select s1_0.order_id,s1_0.ticket_number,s1_0.carrier,s1_0.status,s1_0.issued_at,` | 0.025 |  |
| liste des livraisons, 1re page + compteurs | avant | `SELECT s.id, s.order_id, s.ticket_number, s.status, o.status, s.courier_id, c.di` | 140.029 | orders, shipments, customers… |
| liste des livraisons, 1re page + compteurs | avant | `SELECT count(*) FROM shipments s JOIN orders o ON o.id = s.order_id JOIN custome` | 64.44 | orders, shipments |
| liste des livraisons, 1re page + compteurs | avant | `SELECT status, count(*) FROM shipments GROUP BY status` | 6.24 |  |
| liste des livraisons, 1re page + compteurs | après | `select s1_0.id,s1_0.assigned_at,s1_0.attempts,s1_0.cancel_reason_code,s1_0.cance` | 129.266 | shipments, orders, customers… |
| liste des livraisons, 1re page + compteurs | après | `select count(s1_0.id) from shipments s1_0 join orders o1_0 on o1_0.id=s1_0.order` | 30.081 | orders, shipments |
| liste des livraisons, 1re page + compteurs | après | `select s1_0.status,count(s1_0.id) from shipments s1_0 group by s1_0.status` | 12.59 | shipments |
| liste des livraisons, 1re page + compteurs | après | `select sl1_0.shipment_id,sum(sl1_0.quantity) from shipment_lines sl1_0 where sl1` | 0.204 |  |
| liste des livraisons : état READY + recherche  | avant | `SELECT s.id, s.order_id, s.ticket_number, s.status, o.status, s.courier_id, c.di` | 33.607 | orders, customers, couriers |
| liste des livraisons : état READY + recherche  | avant | `SELECT count(*) FROM shipments s JOIN orders o ON o.id = s.order_id JOIN custome` | 29.423 | orders, customers |
| liste des livraisons : état READY + recherche  | avant | `SELECT status, count(*) FROM shipments GROUP BY status` | 8.793 |  |
| liste des livraisons : état READY + recherche  | après | `select s1_0.id,s1_0.assigned_at,s1_0.attempts,s1_0.cancel_reason_code,s1_0.cance` | 35.27 | orders, customers, couriers |
| liste des livraisons : état READY + recherche  | après | `select count(s1_0.id) from shipments s1_0 join orders o1_0 on o1_0.id=s1_0.order` | 18.562 | orders, customers |
| liste des livraisons : état READY + recherche  | après | `select s1_0.status,count(s1_0.id) from shipments s1_0 group by s1_0.status` | 12.849 | shipments |
| liste des livraisons : état READY + recherche  | après | `select sl1_0.shipment_id,sum(sl1_0.quantity) from shipment_lines sl1_0 where sl1` | 0.196 |  |
| détail d'une livraison | avant | `SELECT s.id, s.order_id, s.ticket_number, s.status, o.status, s.courier_id, c.di` | 0.202 | couriers |
| détail d'une livraison | avant | `SELECT id, event_type, from_status, to_status, actor, actor_role, courier_id, re` | 0.065 |  |
| détail d'une livraison | avant | `SELECT l.order_item_id, i.product_sku, i.product_name, l.quantity, l.delivered_q` | 0.047 |  |
| détail d'une livraison | avant | `SELECT concat_ws(', ', nullif(cu.address_line1, ''), nullif(concat_ws(' ', cu.po` | 0.08 |  |
| détail d'une livraison | avant | `SELECT delivered_to, proof_note, return_qc, return_note FROM shipments WHERE id ` | 0.015 |  |
| détail d'une livraison | avant | `SELECT id, kind, note, reported_by, created_at FROM delivery_incidents WHERE shi` | 0.043 | delivery_incidents |
| détail d'une livraison | après | `select s1_0.id,o1_0.id,s1_0.ticket_number,s1_0.status,o1_0.status,c2_0.id,c2_0.d` | 0.279 | couriers |
| détail d'une livraison | après | `select se1_0.id,se1_0.actor,se1_0.actor_role,se1_0.courier_id,se1_0.details,se1_` | 0.087 |  |
| détail d'une livraison | après | `select oi1_0.id,oi1_0.product_sku,oi1_0.product_name,sl1_0.quantity,sl1_0.delive` | 0.045 |  |
| détail d'une livraison | après | `select s1_0.delivered_to,s1_0.proof_note,s1_0.return_qc,s1_0.return_note from sh` | 0.035 |  |
| détail d'une livraison | après | `select c1_0.address_line1,c1_0.postal_code,c1_0.city,c1_0.country_code from orde` | 0.024 |  |
| détail d'une livraison | après | `select di1_0.id,di1_0.courier_id,di1_0.created_at,di1_0.kind,di1_0.note,di1_0.re` | 0.034 | delivery_incidents |
| liste des livreurs (60) avec charge | avant | `SELECT count(*) FROM shipments WHERE courier_id = $1 AND status IN ('ASSIGNED','` | 0.133 |  |
| liste des livreurs (60) avec charge | avant | `SELECT id, identity_issuer, identity_subject, display_name, phone, zones, capaci` | 0.401 | couriers |
| liste des livreurs (60) avec charge | après | `select c1_0.id,c1_0.display_name,c1_0.phone,c1_0.zones,c1_0.capacity,c1_0.active` | 9.322 | couriers |
| liste des clients, recherche | avant | `SELECT id, company_name, contact_name, email, phone, address_line1, postal_code,` | 6.807 | customers |
| liste des clients, recherche | avant | `SELECT count(*) FROM customers WHERE company_name ILIKE $1 OR email ILIKE $2` | 2.197 | customers |
| liste des clients, recherche | après | `select c1_0.id,c1_0.address_line1,c1_0.auth_issuer,c1_0.auth_subject,c1_0.city,c` | 6.73 | customers |
| liste des clients, recherche | après | `select count(c1_0.id) from customers c1_0 where lower(c1_0.company_name) like $1` | 1.89 | customers |
| devis avec remises (historique d'achat du clie | avant | `SELECT i.product_id, sum(i.quantity)::int, max(coalesce(i.list_unit_price_cents,` | 29.704 | order_items |
| devis avec remises (historique d'achat du clie | avant | `SELECT DISTINCT i.product_id FROM order_items i JOIN orders o ON o.id = i.order_` | 4.382 |  |
| devis avec remises (historique d'achat du clie | avant | `SELECT id FROM customers WHERE auth_issuer = $1 AND auth_subject = $2` | 0.043 |  |
| devis avec remises (historique d'achat du clie | avant | `SELECT trigger_product_id, offered_product_id, discount_percent, model_version F` | 0.029 | cross_sell_offers |
| devis avec remises (historique d'achat du clie | après | `select oi1_0.product_id,sum(oi1_0.quantity),max(coalesce(oi1_0.list_unit_price_c` | 22.465 | order_items |
| devis avec remises (historique d'achat du clie | après | `select distinct oi1_0.product_id from order_items oi1_0 join orders o1_0 on o1_0` | 3.085 |  |
| devis avec remises (historique d'achat du clie | après | `select c1_0.id from customers c1_0 where c1_0.auth_issuer=$1 and c1_0.auth_subje` | 0.052 |  |
| devis avec remises (historique d'achat du clie | après | `select cso1_0.trigger_product_id,cso1_0.offered_product_id,cso1_0.discount_perce` | 0.029 | cross_sell_offers |
| stock : page de 100 lignes | avant | `SELECT product_id, warehouse_id, quantity_on_hand, quantity_reserved, quantity_a` | 0.201 | stock |
| stock : page de 100 lignes | avant | `SELECT count(*) FROM stock_availability WHERE 1=1` | 0.051 | stock |
| stock : page de 100 lignes | après | `select sa1_0.product_id,sa1_0.warehouse_id,sa1_0.is_low,sa1_0.quantity_available` | 0.083 | stock |
| mouvements : 1re page (500 000 lignes) | avant | `SELECT count(*) FROM stock_movements WHERE 1=1` | 55.362 | stock_movements_y2027m01, stock_movements_y2027m02, stock_movements_y2027m03… |
| mouvements : 1re page (500 000 lignes) | avant | `SELECT id, product_id, warehouse_id, movement_type, quantity_delta, reserved_del` | 0.429 |  |
| mouvements : 1re page (500 000 lignes) | après | `select count(sm1_0.id) from stock_movements sm1_0` | 38.856 | stock_movements_y2027m01, stock_movements_y2027m02, stock_movements_y2027m03… |
| mouvements : 1re page (500 000 lignes) | après | `select sm1_0.id,sm1_0.correlation_id,sm1_0.movement_type,sm1_0.occurred_at,sm1_0` | 0.302 |  |
| mouvements : page profonde 5000 | avant | `SELECT id, product_id, warehouse_id, movement_type, quantity_delta, reserved_del` | 285.788 |  |
| mouvements : page profonde 5000 | avant | `SELECT count(*) FROM stock_movements WHERE 1=1` | 39.131 | stock_movements_y2027m01, stock_movements_y2027m02, stock_movements_y2027m03… |
| mouvements : page profonde 5000 | après | `select sm1_0.id,sm1_0.correlation_id,sm1_0.movement_type,sm1_0.occurred_at,sm1_0` | 191.457 |  |
| mouvements : page profonde 5000 | après | `select count(sm1_0.id) from stock_movements sm1_0` | 45.301 | stock_movements_y2027m01, stock_movements_y2027m02, stock_movements_y2027m03… |
| mouvements d'une référence | avant | `SELECT count(*) FROM stock_movements WHERE 1=1 AND product_id = $1` | 4.568 | stock_movements_y2027m01, stock_movements_y2027m02, stock_movements_y2027m03… |
| mouvements d'une référence | avant | `SELECT id, product_id, warehouse_id, movement_type, quantity_delta, reserved_del` | 3.681 |  |
| mouvements d'une référence | après | `select count(sm1_0.id) from stock_movements sm1_0 where sm1_0.product_id=$1` | 7.778 | stock_movements_y2027m01, stock_movements_y2027m02, stock_movements_y2027m03… |
| mouvements d'une référence | après | `select sm1_0.id,sm1_0.correlation_id,sm1_0.movement_type,sm1_0.occurred_at,sm1_0` | 2.982 |  |
| réservations d'une commande | avant | `SELECT order_id, repair_id, status, expires_at FROM reservations WHERE id = $1` | 0.084 |  |
| réservations d'une commande | avant | `SELECT id FROM reservations WHERE 1=1 AND order_id = $1 ORDER BY created_at DESC` | 0.114 |  |
| réservations d'une commande | avant | `SELECT product_id, warehouse_id, quantity FROM reservation_items WHERE reservati` | 0.05 |  |
| réservations d'une commande | après | `select ri1_0.reservation_id,ri1_0.product_id,ri1_0.warehouse_id,ri1_0.quantity f` | 0.054 |  |
| réservations d'une commande | après | `select r1_0.id,r1_0.confirmed_at,r1_0.consumed_at,r1_0.created_at,r1_0.expires_a` | 0.055 |  |
| réservations ACTIVE/CONFIRMED (liste de 200) | avant | `SELECT id FROM reservations WHERE 1=1 AND status = $1 ORDER BY created_at DESC L` | 8.365 |  |
| réservations ACTIVE/CONFIRMED (liste de 200) | avant | `SELECT order_id, repair_id, status, expires_at FROM reservations WHERE id = $1` | 0.023 |  |
| réservations ACTIVE/CONFIRMED (liste de 200) | avant | `SELECT product_id, warehouse_id, quantity FROM reservation_items WHERE reservati` | 0.045 |  |
| réservations ACTIVE/CONFIRMED (liste de 200) | après | `select r1_0.id,r1_0.confirmed_at,r1_0.consumed_at,r1_0.created_at,r1_0.expires_a` | 12.494 |  |
| réservations ACTIVE/CONFIRMED (liste de 200) | après | `select count(r1_0.id) from reservations r1_0 where r1_0.status=$1` | 5.443 |  |
| réservations ACTIVE/CONFIRMED (liste de 200) | après | `select ri1_0.reservation_id,ri1_0.product_id,ri1_0.warehouse_id,ri1_0.quantity f` | 1.482 |  |
| exemplaires IN_STOCK, 1re page | avant | `SELECT id, product_id, warehouse_id, serial_number, status, grade, origin, reser` | 3.805 | units |
| exemplaires IN_STOCK, 1re page | avant | `SELECT count(*) FROM units WHERE 1=1 AND status = $1` | 0.833 |  |
| exemplaires IN_STOCK, 1re page | après | `select u1_0.id,u1_0.certified_at,u1_0.grade,u1_0.installed_at,u1_0.installed_on,` | 1.914 | units |
| exemplaires IN_STOCK, 1re page | après | `select count(u1_0.id) from units u1_0 where u1_0.status=$1` | 0.956 | units |
| disponibilité de 10 références | avant | `SELECT product_id, sum(quantity_on_hand - quantity_reserved) FROM stock WHERE pr` | 0.157 | stock |
| disponibilité de 10 références | après | `select sl1_0.product_id,sum((sl1_0.quantity_on_hand-sl1_0.quantity_reserved)) fr` | 0.093 | stock |

## 4. Transactions et verrous en régime établi (15 passes d'échauffement non comptées, puis 40 passes ; médiane / 90ᵉ centile / maximum, en ms)

| Parcours | transaction la plus longue avant | après | verrou conservé avant | après | instructions avant → après |
|---|---|---|---|---|---|
| création de commande (réservation + paiement + confirmation, saga complète) | 19 / 28 / 38 | 28 / 34 / 51 | 13 / 19 / 30 | 23 / 29 / 40 | 66 → 64.5 |
| annulation d'une commande payée (remboursement + libération) | 12 / 17 / 21 | 13 / 17 / 21 | 7 / 11 / 14 | 10 / 12 / 13 | 42 → 41 |
| réservation de stock (1 ligne) | 16 / 24 / 58 | 14 / 18 / 19 | 11 / 20 / 55 | 11 / 13 / 14 | 12 → 13 |
| réception d'un exemplaire | 8 / 18 / 22 | 6 / 9 / 39 | 0 / 0 / 0 | 0 / 0 / 0 | 4 → 4 |
| contrôle qualité réussi (entrée au stock) | 12 / 22 / 28 | 13 / 21 / 23 | 12 / 22 / 27 | 13 / 20 / 23 | 13 → 14 |
