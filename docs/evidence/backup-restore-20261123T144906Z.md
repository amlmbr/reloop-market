# Sauvegarde / restauration — 20261123T144906Z

Commande : `python scripts/backup_restore_check.py`

```
1. sauvegarde PostgreSQL (rôles globaux sans mots de passe, bases reloop et keycloak)
2. sauvegarde MongoDB (reloop_catalog : documents, index, validateur)
   - globals.sql: 2272 octets
   - keycloak.dump: 273287 octets
   - mongo.archive.gz: 8597 octets
   - reloop.dump: 1000549 octets
3. démarrage de cibles jetables sans réseau (--network none)
4. restauration PostgreSQL : rôles (hors postgres), puis bases avec propriétaires et privilèges
5. comparaison des empreintes (nombre de lignes + md5) sur 34 tables
   OK  inventory.idempotency_keys                      0 lignes
   OK  inventory.outbox_events                       453 lignes
   OK  inventory.quality_checks                        0 lignes
   OK  inventory.reservation_items                   154 lignes
   OK  inventory.reservations                         67 lignes
   OK  inventory.stock                                79 lignes
   OK  inventory.stock_movements                     386 lignes
   OK  inventory.stock_movements_default               0 lignes
   OK  inventory.stock_movements_y2026m08              0 lignes
   OK  inventory.stock_movements_y2026m09            174 lignes
   OK  inventory.stock_movements_y2026m10            212 lignes
   OK  inventory.stock_movements_y2026m11              0 lignes
   OK  inventory.stock_movements_y2026m12              0 lignes
   OK  inventory.stock_movements_y2027m01              0 lignes
   OK  inventory.stock_movements_y2027m02              0 lignes
   OK  inventory.stock_movements_y2027m03              0 lignes
   OK  inventory.stock_movements_y2027m04              0 lignes
   OK  inventory.stock_movements_y2027m05              0 lignes
   OK  inventory.stock_movements_y2027m06              0 lignes
   OK  inventory.unit_events                           0 lignes
   OK  inventory.units                                 0 lignes
   OK  inventory.warehouses                            3 lignes
   OK  orders.customers                               20 lignes
   OK  orders.idempotency_keys                         0 lignes
   OK  orders.order_items                            166 lignes
   OK  orders.order_status_history                   434 lignes
   OK  orders.order_status_transitions                13 lignes
   OK  orders.orders                                  70 lignes
   OK  orders.outbox_events                           70 lignes
   OK  orders.saga_instances                          70 lignes
   OK  payments.idempotency_keys                       0 lignes
   OK  payments.outbox_events                         63 lignes
   OK  payments.payment_attempts                      63 lignes
   OK  payments.payments                              61 lignes
6. fidélité des privilèges après restauration
   OK  orders_svc a USAGE sur orders (obtenu 't')
   OK  orders_svc n'a PAS USAGE sur inventory (obtenu 'f')
   OK  orders_svc n'a PAS le droit DELETE sur orders.orders (obtenu 'f')
   OK  orders_svc a DELETE sur idempotency_keys (obtenu 't')
   OK  base reloop en UTC (obtenu '{TimeZone=UTC}')
7. restauration MongoDB dans la cible isolée
8. comparaison MongoDB (md5 de collection, index, validateur, compteur)
   OK  catalog: c9b91d2f8244b6c6170ad2d80bbfb69e
   OK  counters: 09011f20948d6addf9b810461dce901d
   OK  n: 50
   OK  idx: ['_id_', 'brand', 'category_status_lifecycle_name', 'manufacturer_ref', 'product_id_unique', 'sector_category_status_name', 'sku_unique', 'status_price', 'tags', 'text_name_description']
   OK  validator: True
   OK  level: strict
   OK  counter: 6675
9. cibles jetables supprimées

Résultat : restauration RÉUSSIE
```
