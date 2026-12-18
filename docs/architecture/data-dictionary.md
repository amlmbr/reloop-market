# Dictionnaire de données ReLoop Market

> Généré par `scripts/gen_data_dictionary.py` depuis les bases réelles. Ne pas éditer à la main : modifier les migrations puis régénérer.
> Toutes les données de démonstration sont synthétiques (`is_synthetic` / `synthetic: true`).

Conventions : dates `TIMESTAMPTZ` stockées en UTC (affichage Europe/Paris par la couche présentation) ; montants `BIGINT` en centimes avec devise explicite ; clés étrangères uniquement internes à un schéma.

## Schéma PostgreSQL `orders` — orders-service

Rôles : `orders_owner / orders_svc` (propriétaire pour les migrations / exécution limitée).

### `orders.company_members` (table)

Utilisateurs rattachés à une entreprise cliente (préparation B2B, pas encore utilisé par le service).

| Colonne | Type | Null | Défaut / génération | Note |
|---|---|---|---|---|
| `id` | bigint | non | identity |  |
| `customer_id` | bigint | non |  |  |
| `auth_issuer` | text | non |  |  |
| `auth_subject` | text | non |  |  |
| `role` | text | non |  |  |
| `active` | boolean | non | true |  |
| `created_at` | timestamp with time zone | non | now() |  |

| Contrainte | Type | Définition |
|---|---|---|
| `company_members_auth_subject_check` | CHECK | `CHECK ((length(btrim(auth_subject)) > 0))` |
| `company_members_role_check` | CHECK | `CHECK ((role = ANY (ARRAY['OWNER'::text, 'BUYER'::text, 'VIEWER'::text])))` |
| `company_members_customer_id_fkey` | FOREIGN KEY (interne) | `FOREIGN KEY (customer_id) REFERENCES orders.customers(id) ON DELETE CASCADE` |
| `company_members_pkey` | PRIMARY KEY | `PRIMARY KEY (id)` |
| `company_members_identity_key` | UNIQUE | `UNIQUE (auth_issuer, auth_subject)` |

| Index | Définition |
|---|---|
| `company_members_customer` | `CREATE INDEX company_members_customer ON orders.company_members USING btree (customer_id)` |
| `company_members_identity_key` | `CREATE UNIQUE INDEX company_members_identity_key ON orders.company_members USING btree (auth_issuer, auth_subject)` |
| `company_members_pkey` | `CREATE UNIQUE INDEX company_members_pkey ON orders.company_members USING btree (id)` |

### `orders.courier_positions` (table)

Dernière position seulement (aucun historique de trajet), effacée à la remise du colis.

| Colonne | Type | Null | Défaut / génération | Note |
|---|---|---|---|---|
| `shipment_id` | bigint | non |  |  |
| `latitude` | double precision | non |  |  |
| `longitude` | double precision | non |  |  |
| `accuracy_m` | integer | oui |  |  |
| `simulated` | boolean | non | false |  |
| `recorded_at` | timestamp with time zone | non | now() |  |

| Contrainte | Type | Définition |
|---|---|---|
| `courier_positions_latitude` | CHECK | `CHECK (((latitude >= ('-90'::integer)::double precision) AND (latitude <= (90)::double precision)))` |
| `courier_positions_longitude` | CHECK | `CHECK (((longitude >= ('-180'::integer)::double precision) AND (longitude <= (180)::double precision)))` |
| `courier_positions_shipment_id_fkey` | FOREIGN KEY (interne) | `FOREIGN KEY (shipment_id) REFERENCES orders.shipments(id) ON DELETE CASCADE` |
| `courier_positions_pkey` | PRIMARY KEY | `PRIMARY KEY (shipment_id)` |

| Index | Définition |
|---|---|
| `courier_positions_pkey` | `CREATE UNIQUE INDEX courier_positions_pkey ON orders.courier_positions USING btree (shipment_id)` |

### `orders.couriers` (table)

Livreurs : profil métier (zones, capacité, disponibilité) lié à une identité Keycloak ; un livreur ne voit et ne modifie que ses missions.

| Colonne | Type | Null | Défaut / génération | Note |
|---|---|---|---|---|
| `id` | bigint | non | identity |  |
| `identity_issuer` | text | oui |  |  |
| `identity_subject` | text | oui |  |  |
| `display_name` | text | non |  |  |
| `phone` | text | oui |  |  |
| `zones` | text[] | non | '{}'::text[] |  |
| `capacity` | integer | non | 5 |  |
| `active` | boolean | non | true |  |
| `available` | boolean | non | false |  |
| `is_synthetic` | boolean | non | false |  |
| `version` | bigint | non | 0 |  |
| `created_at` | timestamp with time zone | non | now() |  |
| `updated_at` | timestamp with time zone | non | now() |  |

| Contrainte | Type | Définition |
|---|---|---|
| `couriers_capacity_check` | CHECK | `CHECK (((capacity >= 1) AND (capacity <= 50)))` |
| `couriers_display_name_check` | CHECK | `CHECK ((length(btrim(display_name)) > 0))` |
| `couriers_identity_pair` | CHECK | `CHECK (((identity_issuer IS NULL) = (identity_subject IS NULL)))` |
| `couriers_pkey` | PRIMARY KEY | `PRIMARY KEY (id)` |

| Index | Définition |
|---|---|
| `couriers_identity_uq` | `CREATE UNIQUE INDEX couriers_identity_uq ON orders.couriers USING btree (identity_issuer, identity_subject) WHERE (identity_subject IS NOT NULL)` |
| `couriers_pkey` | `CREATE UNIQUE INDEX couriers_pkey ON orders.couriers USING btree (id)` |

### `orders.cross_sell_offers` (table)

Remises « acheté avec » publiées. Une publication désactive les précédentes (aucune suppression).

| Colonne | Type | Null | Défaut / génération | Note |
|---|---|---|---|---|
| `trigger_product_id` | integer | non |  |  |
| `offered_product_id` | integer | non |  |  |
| `discount_percent` | smallint | non |  |  |
| `score` | double precision | non |  |  |
| `model_version` | text | non |  |  |
| `active` | boolean | non | true |  |
| `published_by` | text | non |  |  |
| `published_at` | timestamp with time zone | non | now() |  |

| Contrainte | Type | Définition |
|---|---|---|
| `cross_sell_offers_discount_percent_check` | CHECK | `CHECK (((discount_percent >= 1) AND (discount_percent <= 30)))` |
| `cross_sell_offers_distinct` | CHECK | `CHECK ((trigger_product_id <> offered_product_id))` |
| `cross_sell_offers_offered_product_id_check` | CHECK | `CHECK ((offered_product_id > 0))` |
| `cross_sell_offers_trigger_product_id_check` | CHECK | `CHECK ((trigger_product_id > 0))` |
| `cross_sell_offers_pkey` | PRIMARY KEY | `PRIMARY KEY (trigger_product_id, offered_product_id)` |

| Index | Définition |
|---|---|
| `cross_sell_offers_pkey` | `CREATE UNIQUE INDEX cross_sell_offers_pkey ON orders.cross_sell_offers USING btree (trigger_product_id, offered_product_id)` |

### `orders.customer_emails` (table)

Un e-mail au plus par commande et par événement (clé primaire) : un rejeu ne renvoie rien.

| Colonne | Type | Null | Défaut / génération | Note |
|---|---|---|---|---|
| `order_id` | bigint | non |  |  |
| `kind` | text | non |  |  |
| `recipient` | text | non |  |  |
| `language` | text | non |  |  |
| `status` | text | non | 'PENDING'::text |  |
| `attempts` | integer | non | 0 |  |
| `next_attempt_at` | timestamp with time zone | non | now() |  |
| `created_at` | timestamp with time zone | non | now() |  |
| `sent_at` | timestamp with time zone | oui |  |  |
| `last_error` | text | oui |  |  |
| `real_status` | text | oui |  |  |
| `real_sent_at` | timestamp with time zone | oui |  |  |

| Contrainte | Type | Définition |
|---|---|---|
| `customer_emails_kind` | CHECK | `CHECK ((kind = ANY (ARRAY['ORDER_CONFIRMED'::text, 'PARCEL_PICKED_UP'::text])))` |
| `customer_emails_language` | CHECK | `CHECK ((language = ANY (ARRAY['fr'::text, 'en'::text])))` |
| `customer_emails_real_status` | CHECK | `CHECK (((real_status IS NULL) OR (real_status = ANY (ARRAY['SENT'::text, 'FAILED'::text, 'SKIPPED_LIMIT'::text]))))` |
| `customer_emails_status` | CHECK | `CHECK ((status = ANY (ARRAY['PENDING'::text, 'SENT'::text, 'FAILED'::text])))` |
| `customer_emails_order_id_fkey` | FOREIGN KEY (interne) | `FOREIGN KEY (order_id) REFERENCES orders.orders(id) ON DELETE CASCADE` |
| `customer_emails_pkey` | PRIMARY KEY | `PRIMARY KEY (order_id, kind)` |

| Index | Définition |
|---|---|
| `customer_emails_due` | `CREATE INDEX customer_emails_due ON orders.customer_emails USING btree (next_attempt_at) WHERE (status = 'PENDING'::text)` |
| `customer_emails_pkey` | `CREATE UNIQUE INDEX customer_emails_pkey ON orders.customer_emails USING btree (order_id, kind)` |
| `customer_emails_real_sent` | `CREATE INDEX customer_emails_real_sent ON orders.customer_emails USING btree (real_sent_at) WHERE (real_status = 'SENT'::text)` |

### `orders.customers` (table)

Client commercial (entreprise de réparation). Distinct d'un compte utilisateur.

| Colonne | Type | Null | Défaut / génération | Note |
|---|---|---|---|---|
| `id` | bigint | non | identity |  |
| `company_name` | text | non |  |  |
| `contact_name` | text | oui |  |  |
| `email` | text | non |  |  |
| `phone` | text | oui |  |  |
| `address_line1` | text | oui |  |  |
| `postal_code` | text | oui |  |  |
| `city` | text | oui |  |  |
| `country_code` | character(2) | non | 'FR'::bpchar |  |
| `auth_issuer` | text | oui |  |  |
| `auth_subject` | text | oui |  | Claim sub Keycloak (identifiant stable). Jamais l'email. Association contrôlée côté serveur. |
| `is_synthetic` | boolean | non | false |  |
| `created_at` | timestamp with time zone | non | now() |  |
| `updated_at` | timestamp with time zone | non | now() |  |
| `customer_type` | text | non | 'PROFESSIONAL'::text |  |

| Contrainte | Type | Définition |
|---|---|---|
| `customers_auth_pair` | CHECK | `CHECK (((auth_issuer IS NULL) = (auth_subject IS NULL)))` |
| `customers_company_name_check` | CHECK | `CHECK ((length(btrim(company_name)) > 0))` |
| `customers_country_upper` | CHECK | `CHECK (((country_code)::text = upper((country_code)::text)))` |
| `customers_email_normalized` | CHECK | `CHECK (((email = lower(btrim(email))) AND (email ~ '^[^@[:space:]]+@[^@[:space:]]+$'::text)))` |
| `customers_type_valid` | CHECK | `CHECK ((customer_type = ANY (ARRAY['PROFESSIONAL'::text, 'INDIVIDUAL'::text])))` |
| `customers_pkey` | PRIMARY KEY | `PRIMARY KEY (id)` |
| `customers_auth_key` | UNIQUE | `UNIQUE (auth_issuer, auth_subject)` |
| `customers_email_key` | UNIQUE | `UNIQUE (email)` |

| Index | Définition |
|---|---|
| `customers_auth_key` | `CREATE UNIQUE INDEX customers_auth_key ON orders.customers USING btree (auth_issuer, auth_subject)` |
| `customers_email_key` | `CREATE UNIQUE INDEX customers_email_key ON orders.customers USING btree (email)` |
| `customers_pkey` | `CREATE UNIQUE INDEX customers_pkey ON orders.customers USING btree (id)` |

### `orders.delivery_incidents` (table)

| Colonne | Type | Null | Défaut / génération | Note |
|---|---|---|---|---|
| `id` | bigint | non | identity |  |
| `shipment_id` | bigint | non |  |  |
| `courier_id` | bigint | oui |  |  |
| `kind` | text | non |  |  |
| `note` | text | oui |  |  |
| `reported_by` | text | non |  |  |
| `created_at` | timestamp with time zone | non | now() |  |

| Contrainte | Type | Définition |
|---|---|---|
| `delivery_incidents_kind_check` | CHECK | `CHECK ((kind = ANY (ARRAY['CUSTOMER_ABSENT'::text, 'ADDRESS_ISSUE'::text, 'DAMAGED_PARCEL'::text, 'REFUSED'::text, 'OTHER'::text])))` |
| `delivery_incidents_note_check` | CHECK | `CHECK (((note IS NULL) OR (length(note) <= 500)))` |
| `delivery_incidents_other_needs_note` | CHECK | `CHECK (((kind <> 'OTHER'::text) OR (length(btrim(COALESCE(note, ''::text))) > 0)))` |
| `delivery_incidents_courier_id_fkey` | FOREIGN KEY (interne) | `FOREIGN KEY (courier_id) REFERENCES orders.couriers(id)` |
| `delivery_incidents_shipment_id_fkey` | FOREIGN KEY (interne) | `FOREIGN KEY (shipment_id) REFERENCES orders.shipments(id)` |
| `delivery_incidents_pkey` | PRIMARY KEY | `PRIMARY KEY (id)` |

| Index | Définition |
|---|---|
| `delivery_incidents_pkey` | `CREATE UNIQUE INDEX delivery_incidents_pkey ON orders.delivery_incidents USING btree (id)` |
| `delivery_incidents_shipment_idx` | `CREATE INDEX delivery_incidents_shipment_idx ON orders.delivery_incidents USING btree (shipment_id, created_at)` |

### `orders.idempotency_keys` (table)

| Colonne | Type | Null | Défaut / génération | Note |
|---|---|---|---|---|
| `scope` | text | non |  |  |
| `actor` | text | non |  |  |
| `idem_key` | text | non |  |  |
| `request_hash` | character(64) | non |  |  |
| `state` | text | non |  |  |
| `response_status` | integer | oui |  |  |
| `response_body` | jsonb | oui |  |  |
| `created_at` | timestamp with time zone | non | now() |  |
| `expires_at` | timestamp with time zone | non |  |  |

| Contrainte | Type | Définition |
|---|---|---|
| `idem_completed_has_status` | CHECK | `CHECK (((state <> 'COMPLETED'::text) OR (response_status IS NOT NULL)))` |
| `idempotency_keys_state_check` | CHECK | `CHECK ((state = ANY (ARRAY['IN_PROGRESS'::text, 'COMPLETED'::text])))` |
| `idempotency_keys_pkey` | PRIMARY KEY | `PRIMARY KEY (scope, actor, idem_key)` |

| Index | Définition |
|---|---|
| `idempotency_expires_idx` | `CREATE INDEX idempotency_expires_idx ON orders.idempotency_keys USING btree (expires_at)` |
| `idempotency_keys_pkey` | `CREATE UNIQUE INDEX idempotency_keys_pkey ON orders.idempotency_keys USING btree (scope, actor, idem_key)` |

### `orders.order_items` (table)

| Colonne | Type | Null | Défaut / génération | Note |
|---|---|---|---|---|
| `id` | bigint | non | identity |  |
| `order_id` | bigint | non |  |  |
| `product_id` | integer | non |  |  |
| `product_sku` | text | non |  |  |
| `product_name` | text | non |  |  |
| `quantity` | integer | non |  |  |
| `unit_price_cents` | bigint | non |  |  |
| `line_total_cents` | bigint | oui | généré : ((quantity)::bigint * unit_price_cents) |  |
| `discount_percent` | smallint | non | 0 |  |
| `list_unit_price_cents` | bigint | oui |  | Prix catalogue avant remise ; NULL pour les commandes antérieures aux remises. |

| Contrainte | Type | Définition |
|---|---|---|
| `order_items_discount_percent_check` | CHECK | `CHECK (((discount_percent >= 0) AND (discount_percent <= 30)))` |
| `order_items_list_price_check` | CHECK | `CHECK (((list_unit_price_cents IS NULL) OR (list_unit_price_cents >= unit_price_cents)))` |
| `order_items_product_id_check` | CHECK | `CHECK ((product_id > 0))` |
| `order_items_quantity_check` | CHECK | `CHECK (((quantity > 0) AND (quantity <= 10000)))` |
| `order_items_unit_price_cents_check` | CHECK | `CHECK ((unit_price_cents >= 0))` |
| `order_items_order_id_fkey` | FOREIGN KEY (interne) | `FOREIGN KEY (order_id) REFERENCES orders.orders(id)` |
| `order_items_pkey` | PRIMARY KEY | `PRIMARY KEY (id)` |
| `order_items_order_product_key` | UNIQUE | `UNIQUE (order_id, product_id)` |

| Index | Définition |
|---|---|
| `order_items_order_product_key` | `CREATE UNIQUE INDEX order_items_order_product_key ON orders.order_items USING btree (order_id, product_id)` |
| `order_items_pkey` | `CREATE UNIQUE INDEX order_items_pkey ON orders.order_items USING btree (id)` |
| `order_items_product_idx` | `CREATE INDEX order_items_product_idx ON orders.order_items USING btree (product_id)` |

### `orders.order_status_history` (table)

| Colonne | Type | Null | Défaut / génération | Note |
|---|---|---|---|---|
| `id` | bigint | non | identity |  |
| `order_id` | bigint | non |  |  |
| `from_status` | text | oui |  |  |
| `to_status` | text | non |  |  |
| `changed_at` | timestamp with time zone | non | now() |  |
| `actor` | text | oui |  |  |
| `correlation_id` | text | oui |  |  |

| Contrainte | Type | Définition |
|---|---|---|
| `order_status_history_to_valid` | CHECK | `CHECK ((to_status = ANY (ARRAY['PENDING'::text, 'STOCK_RESERVED'::text, 'PAYMENT_PENDING'::text, 'PAID'::text, 'PREPARING'::text, 'SHIPPED'::text, 'DELIVERED'::text, 'PAYMENT_FAILED'::text, 'CANCELLED'::text, 'COMPENSATION_PENDING'::text, 'CANCELLING'::text, 'RETURNED'::text])))` |
| `order_status_history_order_id_fkey` | FOREIGN KEY (interne) | `FOREIGN KEY (order_id) REFERENCES orders.orders(id)` |
| `order_status_history_pkey` | PRIMARY KEY | `PRIMARY KEY (id)` |

| Index | Définition |
|---|---|
| `order_status_history_order_idx` | `CREATE INDEX order_status_history_order_idx ON orders.order_status_history USING btree (order_id, changed_at)` |
| `order_status_history_pkey` | `CREATE UNIQUE INDEX order_status_history_pkey ON orders.order_status_history USING btree (id)` |

### `orders.order_status_transitions` (table)

| Colonne | Type | Null | Défaut / génération | Note |
|---|---|---|---|---|
| `from_status` | text | non |  |  |
| `to_status` | text | non |  |  |

| Contrainte | Type | Définition |
|---|---|---|
| `order_status_transitions_pkey` | PRIMARY KEY | `PRIMARY KEY (from_status, to_status)` |

| Index | Définition |
|---|---|
| `order_status_transitions_pkey` | `CREATE UNIQUE INDEX order_status_transitions_pkey ON orders.order_status_transitions USING btree (from_status, to_status)` |

### `orders.orders` (table)

| Colonne | Type | Null | Défaut / génération | Note |
|---|---|---|---|---|
| `id` | bigint | non | identity |  |
| `customer_id` | bigint | non |  |  |
| `status` | text | non | 'PENDING'::text |  |
| `total_cents` | bigint | non |  |  |
| `currency` | character(3) | non | 'EUR'::bpchar |  |
| `is_synthetic` | boolean | non | false |  |
| `version` | bigint | non | 0 |  |
| `created_at` | timestamp with time zone | non | now() |  |
| `updated_at` | timestamp with time zone | non | now() |  |

| Contrainte | Type | Définition |
|---|---|---|
| `orders_currency_check` | CHECK | `CHECK (((currency)::text = upper((currency)::text)))` |
| `orders_status_valid` | CHECK | `CHECK ((status = ANY (ARRAY['PENDING'::text, 'STOCK_RESERVED'::text, 'PAYMENT_PENDING'::text, 'PAID'::text, 'PREPARING'::text, 'SHIPPED'::text, 'DELIVERED'::text, 'PAYMENT_FAILED'::text, 'CANCELLED'::text, 'COMPENSATION_PENDING'::text, 'CANCELLING'::text, 'RETURNED'::text])))` |
| `orders_total_cents_check` | CHECK | `CHECK ((total_cents >= 0))` |
| `orders_customer_id_fkey` | FOREIGN KEY (interne) | `FOREIGN KEY (customer_id) REFERENCES orders.customers(id)` |
| `orders_pkey` | PRIMARY KEY | `PRIMARY KEY (id)` |

| Index | Définition |
|---|---|
| `orders_created_idx` | `CREATE INDEX orders_created_idx ON orders.orders USING btree (created_at DESC)` |
| `orders_customer_created_idx` | `CREATE INDEX orders_customer_created_idx ON orders.orders USING btree (customer_id, created_at DESC)` |
| `orders_pkey` | `CREATE UNIQUE INDEX orders_pkey ON orders.orders USING btree (id)` |
| `orders_status_created_idx` | `CREATE INDEX orders_status_created_idx ON orders.orders USING btree (status, created_at DESC)` |

### `orders.outbox_events` (table)

| Colonne | Type | Null | Défaut / génération | Note |
|---|---|---|---|---|
| `event_id` | uuid | non |  |  |
| `event_type` | text | non |  |  |
| `schema_version` | integer | non |  |  |
| `aggregate_type` | text | non |  |  |
| `aggregate_id` | text | non |  |  |
| `correlation_id` | text | non |  |  |
| `occurred_at` | timestamp with time zone | non |  |  |
| `payload` | jsonb | non |  |  |
| `created_at` | timestamp with time zone | non | now() |  |
| `published_at` | timestamp with time zone | oui |  |  |
| `publish_attempts` | integer | non | 0 |  |

| Contrainte | Type | Définition |
|---|---|---|
| `outbox_events_schema_version_check` | CHECK | `CHECK ((schema_version >= 1))` |
| `outbox_events_pkey` | PRIMARY KEY | `PRIMARY KEY (event_id)` |

| Index | Définition |
|---|---|
| `outbox_events_pkey` | `CREATE UNIQUE INDEX outbox_events_pkey ON orders.outbox_events USING btree (event_id)` |
| `outbox_unpublished_idx` | `CREATE INDEX outbox_unpublished_idx ON orders.outbox_events USING btree (occurred_at, event_id) WHERE (published_at IS NULL)` |

### `orders.saga_instances` (table)

| Colonne | Type | Null | Défaut / génération | Note |
|---|---|---|---|---|
| `id` | uuid | non |  |  |
| `order_id` | bigint | non |  |  |
| `state` | text | non |  |  |
| `steps_completed` | jsonb | non | '[]'::jsonb |  |
| `reservation_id` | uuid | oui |  |  |
| `payment_id` | uuid | oui |  |  |
| `last_error` | text | oui |  |  |
| `attempt_count` | integer | non | 0 |  |
| `next_action` | text | oui |  |  |
| `next_action_at` | timestamp with time zone | oui |  |  |
| `version` | bigint | non | 0 |  |
| `created_at` | timestamp with time zone | non | now() |  |
| `updated_at` | timestamp with time zone | non | now() |  |

| Contrainte | Type | Définition |
|---|---|---|
| `saga_instances_attempt_count_check` | CHECK | `CHECK ((attempt_count >= 0))` |
| `saga_next_action_pair` | CHECK | `CHECK (((next_action IS NULL) = (next_action_at IS NULL)))` |
| `saga_state_valid` | CHECK | `CHECK ((state = ANY (ARRAY['STARTED'::text, 'STOCK_RESERVING'::text, 'STOCK_RESERVED'::text, 'PAYMENT_PENDING'::text, 'PAYMENT_UNKNOWN'::text, 'COMPLETED'::text, 'COMPENSATING'::text, 'COMPENSATED'::text, 'COMPENSATION_FAILED'::text, 'FAILED'::text, 'CANCELLING'::text, 'CANCELLED'::text])))` |
| `saga_instances_order_id_fkey` | FOREIGN KEY (interne) | `FOREIGN KEY (order_id) REFERENCES orders.orders(id)` |
| `saga_instances_pkey` | PRIMARY KEY | `PRIMARY KEY (id)` |
| `saga_instances_order_id_key` | UNIQUE | `UNIQUE (order_id)` |

| Index | Définition |
|---|---|
| `saga_instances_order_id_key` | `CREATE UNIQUE INDEX saga_instances_order_id_key ON orders.saga_instances USING btree (order_id)` |
| `saga_instances_pkey` | `CREATE UNIQUE INDEX saga_instances_pkey ON orders.saga_instances USING btree (id)` |
| `saga_next_action_idx` | `CREATE INDEX saga_next_action_idx ON orders.saga_instances USING btree (next_action_at) WHERE (next_action IS NOT NULL)` |

### `orders.shipment_events` (table)

| Colonne | Type | Null | Défaut / génération | Note |
|---|---|---|---|---|
| `id` | bigint | non | identity |  |
| `shipment_id` | bigint | non |  |  |
| `event_type` | text | non |  |  |
| `from_status` | text | oui |  |  |
| `to_status` | text | non |  |  |
| `actor` | text | non |  |  |
| `actor_role` | text | non |  |  |
| `courier_id` | bigint | oui |  |  |
| `reason` | text | oui |  |  |
| `idem_key` | text | oui |  |  |
| `details` | jsonb | non | '{}'::jsonb |  |
| `correlation_id` | text | oui |  |  |
| `occurred_at` | timestamp with time zone | non | now() |  |

| Contrainte | Type | Définition |
|---|---|---|
| `shipment_events_event_type_check` | CHECK | `CHECK ((event_type = ANY (ARRAY['READY'::text, 'ASSIGNED'::text, 'REASSIGNED'::text, 'UNASSIGNED'::text, 'PICKED_UP'::text, 'IN_DELIVERY'::text, 'DELIVERED'::text, 'FAILED_ATTEMPT'::text, 'RETRY'::text, 'RETURN_STARTED'::text, 'RETURNED'::text, 'CANCELLED'::text])))` |
| `shipment_events_reason_check` | CHECK | `CHECK (((reason IS NULL) OR (length(reason) <= 300)))` |
| `shipment_events_courier_id_fkey` | FOREIGN KEY (interne) | `FOREIGN KEY (courier_id) REFERENCES orders.couriers(id)` |
| `shipment_events_shipment_id_fkey` | FOREIGN KEY (interne) | `FOREIGN KEY (shipment_id) REFERENCES orders.shipments(id)` |
| `shipment_events_pkey` | PRIMARY KEY | `PRIMARY KEY (id)` |

| Index | Définition |
|---|---|
| `shipment_events_idem_uq` | `CREATE UNIQUE INDEX shipment_events_idem_uq ON orders.shipment_events USING btree (shipment_id, idem_key) WHERE (idem_key IS NOT NULL)` |
| `shipment_events_pkey` | `CREATE UNIQUE INDEX shipment_events_pkey ON orders.shipment_events USING btree (id)` |
| `shipment_events_shipment_idx` | `CREATE INDEX shipment_events_shipment_idx ON orders.shipment_events USING btree (shipment_id, occurred_at, id)` |

### `orders.shipment_lines` (table)

| Colonne | Type | Null | Défaut / génération | Note |
|---|---|---|---|---|
| `shipment_id` | bigint | non |  |  |
| `order_item_id` | bigint | non |  |  |
| `quantity` | integer | non |  |  |
| `delivered_quantity` | integer | non | 0 |  |

| Contrainte | Type | Définition |
|---|---|---|
| `shipment_lines_delivered_quantity_check` | CHECK | `CHECK ((delivered_quantity >= 0))` |
| `shipment_lines_not_over` | CHECK | `CHECK ((delivered_quantity <= quantity))` |
| `shipment_lines_quantity_check` | CHECK | `CHECK ((quantity > 0))` |
| `shipment_lines_order_item_id_fkey` | FOREIGN KEY (interne) | `FOREIGN KEY (order_item_id) REFERENCES orders.order_items(id)` |
| `shipment_lines_shipment_id_fkey` | FOREIGN KEY (interne) | `FOREIGN KEY (shipment_id) REFERENCES orders.shipments(id)` |
| `shipment_lines_pkey` | PRIMARY KEY | `PRIMARY KEY (shipment_id, order_item_id)` |

| Index | Définition |
|---|---|
| `shipment_lines_pkey` | `CREATE UNIQUE INDEX shipment_lines_pkey ON orders.shipment_lines USING btree (shipment_id, order_item_id)` |

### `orders.shipments` (table)

Un envoi par commande payée : ticket de suivi, prise en charge par le livreur, livraison, annulation avec motif.

| Colonne | Type | Null | Défaut / génération | Note |
|---|---|---|---|---|
| `id` | bigint | non | identity |  |
| `order_id` | bigint | non |  |  |
| `ticket_number` | text | non |  |  |
| `carrier` | text | non | 'Transporteur simulé'::text |  |
| `status` | text | non | 'TICKET_ISSUED'::text |  |
| `issued_at` | timestamp with time zone | non | now() |  |
| `picked_up_at` | timestamp with time zone | oui |  |  |
| `delivered_at` | timestamp with time zone | oui |  |  |
| `cancel_reason_code` | text | oui |  |  |
| `cancel_reason_text` | text | oui |  |  |
| `cancel_requested_by` | text | oui |  |  |
| `cancel_requested_at` | timestamp with time zone | oui |  |  |
| `cancelled_at` | timestamp with time zone | oui |  |  |
| `courier_id` | bigint | oui |  |  |
| `ready_at` | timestamp with time zone | oui |  |  |
| `assigned_at` | timestamp with time zone | oui |  |  |
| `in_delivery_at` | timestamp with time zone | oui |  |  |
| `attempts` | integer | non | 0 |  |
| `version` | bigint | non | 0 |  |
| `delivered_to` | text | oui |  |  |
| `proof_note` | text | oui |  |  |
| `return_started_at` | timestamp with time zone | oui |  |  |
| `returned_at` | timestamp with time zone | oui |  |  |
| `return_qc` | text | oui |  |  |
| `return_note` | text | oui |  |  |

| Contrainte | Type | Définition |
|---|---|---|
| `shipments_attempts_check` | CHECK | `CHECK (((attempts >= 0) AND (attempts <= 3)))` |
| `shipments_cancel_reason_code_check` | CHECK | `CHECK ((cancel_reason_code = ANY (ARRAY['CHANGED_MIND'::text, 'ORDERED_BY_MISTAKE'::text, 'FOUND_BETTER_PRICE'::text, 'DELIVERY_TOO_LONG'::text, 'WRONG_PRODUCT'::text, 'OTHER'::text])))` |
| `shipments_cancel_reason_text_check` | CHECK | `CHECK (((cancel_reason_text IS NULL) OR (length(cancel_reason_text) <= 300)))` |
| `shipments_cancel_request_complete` | CHECK | `CHECK (((cancel_reason_code IS NULL) = (cancel_requested_at IS NULL)))` |
| `shipments_cancelled_has_reason` | CHECK | `CHECK (((status <> 'CANCELLED'::text) OR ((cancel_reason_code IS NOT NULL) AND (cancelled_at IS NOT NULL))))` |
| `shipments_courier_required` | CHECK | `CHECK (((status <> ALL (ARRAY['ASSIGNED'::text, 'IN_DELIVERY'::text])) OR (courier_id IS NOT NULL)))` |
| `shipments_delivered_to_check` | CHECK | `CHECK (((delivered_to IS NULL) OR (length(delivered_to) <= 120)))` |
| `shipments_other_needs_text` | CHECK | `CHECK (((cancel_reason_code IS DISTINCT FROM 'OTHER'::text) OR (length(btrim(COALESCE(cancel_reason_text, ''::text))) > 0)))` |
| `shipments_proof_note_check` | CHECK | `CHECK (((proof_note IS NULL) OR (length(proof_note) <= 300)))` |
| `shipments_return_note_check` | CHECK | `CHECK (((return_note IS NULL) OR (length(return_note) <= 300)))` |
| `shipments_return_qc_check` | CHECK | `CHECK ((return_qc = ANY (ARRAY['OK'::text, 'DAMAGED'::text])))` |
| `shipments_returned_has_qc` | CHECK | `CHECK (((status <> 'RETURNED'::text) OR ((return_qc IS NOT NULL) AND (returned_at IS NOT NULL))))` |
| `shipments_status_check` | CHECK | `CHECK ((status = ANY (ARRAY['TICKET_ISSUED'::text, 'READY'::text, 'ASSIGNED'::text, 'PICKED_UP'::text, 'IN_DELIVERY'::text, 'DELIVERED'::text, 'FAILED_ATTEMPT'::text, 'RETURNING'::text, 'RETURNED'::text, 'CANCELLED'::text])))` |
| `shipments_ticket_number_check` | CHECK | `CHECK ((ticket_number ~ '^LIV-[0-9]{8}-[A-Z0-9]{6}$'::text))` |
| `shipments_courier_id_fkey` | FOREIGN KEY (interne) | `FOREIGN KEY (courier_id) REFERENCES orders.couriers(id)` |
| `shipments_order_id_fkey` | FOREIGN KEY (interne) | `FOREIGN KEY (order_id) REFERENCES orders.orders(id)` |
| `shipments_pkey` | PRIMARY KEY | `PRIMARY KEY (id)` |
| `shipments_order_id_key` | UNIQUE | `UNIQUE (order_id)` |
| `shipments_ticket_number_key` | UNIQUE | `UNIQUE (ticket_number)` |

| Index | Définition |
|---|---|
| `shipments_courier_idx` | `CREATE INDEX shipments_courier_idx ON orders.shipments USING btree (courier_id, status) WHERE (courier_id IS NOT NULL)` |
| `shipments_order_id_key` | `CREATE UNIQUE INDEX shipments_order_id_key ON orders.shipments USING btree (order_id)` |
| `shipments_pkey` | `CREATE UNIQUE INDEX shipments_pkey ON orders.shipments USING btree (id)` |
| `shipments_status_idx` | `CREATE INDEX shipments_status_idx ON orders.shipments USING btree (status)` |
| `shipments_ticket_number_key` | `CREATE UNIQUE INDEX shipments_ticket_number_key ON orders.shipments USING btree (ticket_number)` |

### `orders.user_preferences` (table)

Préférences personnelles (distinctes des paramètres de la plateforme). updated_at = date du CHOIX, pour départager appareil et compte.

| Colonne | Type | Null | Défaut / génération | Note |
|---|---|---|---|---|
| `auth_issuer` | text | non |  |  |
| `auth_subject` | text | non |  |  |
| `language` | text | non |  |  |
| `theme` | text | non | 'system'::text |  |
| `updated_at` | timestamp with time zone | non | now() |  |

| Contrainte | Type | Définition |
|---|---|---|
| `user_preferences_language` | CHECK | `CHECK ((language = ANY (ARRAY['fr'::text, 'en'::text])))` |
| `user_preferences_theme` | CHECK | `CHECK ((theme = ANY (ARRAY['light'::text, 'dark'::text, 'system'::text])))` |
| `user_preferences_pkey` | PRIMARY KEY | `PRIMARY KEY (auth_issuer, auth_subject)` |

| Index | Définition |
|---|---|
| `user_preferences_pkey` | `CREATE UNIQUE INDEX user_preferences_pkey ON orders.user_preferences USING btree (auth_issuer, auth_subject)` |

### Triggers

| Table | Trigger | Définition |
|---|---|---|
| `company_members` | `company_members_single_company` | `CREATE TRIGGER company_members_single_company BEFORE INSERT OR UPDATE ON orders.company_members FOR EACH ROW EXECUTE FUNCTION orders.company_member_single_company()` |
| `customers` | `customers_touch` | `CREATE TRIGGER customers_touch BEFORE UPDATE ON orders.customers FOR EACH ROW EXECUTE FUNCTION orders.touch_updated_at()` |
| `orders` | `orders_status_guard` | `CREATE TRIGGER orders_status_guard BEFORE INSERT OR UPDATE OF status ON orders.orders FOR EACH ROW EXECUTE FUNCTION orders.enforce_order_status_transition()` |
| `orders` | `orders_touch` | `CREATE TRIGGER orders_touch BEFORE UPDATE ON orders.orders FOR EACH ROW EXECUTE FUNCTION orders.touch_updated_at()` |
| `saga_instances` | `saga_touch` | `CREATE TRIGGER saga_touch BEFORE UPDATE ON orders.saga_instances FOR EACH ROW EXECUTE FUNCTION orders.touch_updated_at()` |

## Schéma PostgreSQL `inventory` — stock-service

Rôles : `inventory_owner / inventory_svc` (propriétaire pour les migrations / exécution limitée).

### `inventory.stock_availability` (vue)

| Colonne | Type | Null | Défaut / génération | Note |
|---|---|---|---|---|
| `product_id` | integer | oui |  |  |
| `warehouse_id` | bigint | oui |  |  |
| `quantity_on_hand` | integer | oui |  |  |
| `quantity_reserved` | integer | oui |  |  |
| `quantity_available` | integer | oui |  |  |
| `reorder_threshold` | integer | oui |  |  |
| `is_low` | boolean | oui |  |  |

### `inventory.warehouse_occupancy` (vue)

| Colonne | Type | Null | Défaut / génération | Note |
|---|---|---|---|---|
| `warehouse_id` | bigint | oui |  |  |
| `code` | text | oui |  |  |
| `name` | text | oui |  |  |
| `capacity_units` | integer | oui |  |  |
| `used_units` | bigint | oui |  |  |
| `reserved_units` | bigint | oui |  |  |
| `fill_rate_pct` | numeric | oui |  |  |
| `status` | text | oui |  |  |

### `inventory.idempotency_keys` (table)

| Colonne | Type | Null | Défaut / génération | Note |
|---|---|---|---|---|
| `scope` | text | non |  |  |
| `actor` | text | non |  |  |
| `idem_key` | text | non |  |  |
| `request_hash` | character(64) | non |  |  |
| `state` | text | non |  |  |
| `response_status` | integer | oui |  |  |
| `response_body` | jsonb | oui |  |  |
| `created_at` | timestamp with time zone | non | now() |  |
| `expires_at` | timestamp with time zone | non |  |  |

| Contrainte | Type | Définition |
|---|---|---|
| `idem_completed_has_status` | CHECK | `CHECK (((state <> 'COMPLETED'::text) OR (response_status IS NOT NULL)))` |
| `idempotency_keys_state_check` | CHECK | `CHECK ((state = ANY (ARRAY['IN_PROGRESS'::text, 'COMPLETED'::text])))` |
| `idempotency_keys_pkey` | PRIMARY KEY | `PRIMARY KEY (scope, actor, idem_key)` |

| Index | Définition |
|---|---|
| `idempotency_expires_idx` | `CREATE INDEX idempotency_expires_idx ON inventory.idempotency_keys USING btree (expires_at)` |
| `idempotency_keys_pkey` | `CREATE UNIQUE INDEX idempotency_keys_pkey ON inventory.idempotency_keys USING btree (scope, actor, idem_key)` |

### `inventory.outbox_events` (table)

| Colonne | Type | Null | Défaut / génération | Note |
|---|---|---|---|---|
| `event_id` | uuid | non |  |  |
| `event_type` | text | non |  |  |
| `schema_version` | integer | non |  |  |
| `aggregate_type` | text | non |  |  |
| `aggregate_id` | text | non |  |  |
| `correlation_id` | text | non |  |  |
| `occurred_at` | timestamp with time zone | non |  |  |
| `payload` | jsonb | non |  |  |
| `created_at` | timestamp with time zone | non | now() |  |
| `published_at` | timestamp with time zone | oui |  |  |
| `publish_attempts` | integer | non | 0 |  |

| Contrainte | Type | Définition |
|---|---|---|
| `outbox_events_schema_version_check` | CHECK | `CHECK ((schema_version >= 1))` |
| `outbox_events_pkey` | PRIMARY KEY | `PRIMARY KEY (event_id)` |

| Index | Définition |
|---|---|
| `outbox_events_pkey` | `CREATE UNIQUE INDEX outbox_events_pkey ON inventory.outbox_events USING btree (event_id)` |
| `outbox_unpublished_idx` | `CREATE INDEX outbox_unpublished_idx ON inventory.outbox_events USING btree (occurred_at, event_id) WHERE (published_at IS NULL)` |

### `inventory.quality_checks` (table)

| Colonne | Type | Null | Défaut / génération | Note |
|---|---|---|---|---|
| `id` | bigint | non | identity |  |
| `unit_id` | uuid | non |  |  |
| `check_type` | text | non |  |  |
| `result` | text | non |  |  |
| `grade` | text | oui |  |  |
| `measurements` | jsonb | non | '{}'::jsonb |  |
| `notes` | text | oui |  |  |
| `inspector` | text | non |  |  |
| `checked_at` | timestamp with time zone | non | now() |  |

| Contrainte | Type | Définition |
|---|---|---|
| `quality_checks_grade_valid` | CHECK | `CHECK (((grade IS NULL) OR (grade = ANY (ARRAY['A'::text, 'B'::text, 'C'::text]))))` |
| `quality_checks_inspector_check` | CHECK | `CHECK ((length(btrim(inspector)) > 0))` |
| `quality_checks_pass_has_grade` | CHECK | `CHECK (((result <> 'PASS'::text) OR (grade IS NOT NULL)))` |
| `quality_checks_result_valid` | CHECK | `CHECK ((result = ANY (ARRAY['PASS'::text, 'FAIL'::text])))` |
| `quality_checks_type_valid` | CHECK | `CHECK ((check_type = ANY (ARRAY['VISUAL'::text, 'FUNCTIONAL'::text, 'ELECTRICAL'::text, 'PRESSURE'::text, 'CLEANING'::text])))` |
| `quality_checks_unit_id_fkey` | FOREIGN KEY (interne) | `FOREIGN KEY (unit_id) REFERENCES inventory.units(id)` |
| `quality_checks_pkey` | PRIMARY KEY | `PRIMARY KEY (id)` |

| Index | Définition |
|---|---|
| `quality_checks_pkey` | `CREATE UNIQUE INDEX quality_checks_pkey ON inventory.quality_checks USING btree (id)` |
| `quality_checks_unit_idx` | `CREATE INDEX quality_checks_unit_idx ON inventory.quality_checks USING btree (unit_id, checked_at)` |

### `inventory.reservation_items` (table)

| Colonne | Type | Null | Défaut / génération | Note |
|---|---|---|---|---|
| `id` | bigint | non | identity |  |
| `reservation_id` | uuid | non |  |  |
| `product_id` | integer | non |  |  |
| `warehouse_id` | bigint | non |  |  |
| `quantity` | integer | non |  |  |

| Contrainte | Type | Définition |
|---|---|---|
| `reservation_items_quantity_check` | CHECK | `CHECK ((quantity > 0))` |
| `reservation_items_reservation_id_fkey` | FOREIGN KEY (interne) | `FOREIGN KEY (reservation_id) REFERENCES inventory.reservations(id)` |
| `reservation_items_stock_fk` | FOREIGN KEY (interne) | `FOREIGN KEY (product_id, warehouse_id) REFERENCES inventory.stock(product_id, warehouse_id)` |
| `reservation_items_pkey` | PRIMARY KEY | `PRIMARY KEY (id)` |
| `reservation_items_key` | UNIQUE | `UNIQUE (reservation_id, product_id, warehouse_id)` |

| Index | Définition |
|---|---|
| `reservation_items_key` | `CREATE UNIQUE INDEX reservation_items_key ON inventory.reservation_items USING btree (reservation_id, product_id, warehouse_id)` |
| `reservation_items_pkey` | `CREATE UNIQUE INDEX reservation_items_pkey ON inventory.reservation_items USING btree (id)` |
| `reservation_items_stock_idx` | `CREATE INDEX reservation_items_stock_idx ON inventory.reservation_items USING btree (product_id, warehouse_id)` |

### `inventory.reservations` (table)

| Colonne | Type | Null | Défaut / génération | Note |
|---|---|---|---|---|
| `id` | uuid | non |  |  |
| `order_id` | bigint | oui |  |  |
| `idempotency_ref` | text | non |  |  |
| `status` | text | non | 'ACTIVE'::text |  |
| `expires_at` | timestamp with time zone | oui |  |  |
| `release_reason` | text | oui |  |  |
| `confirmed_at` | timestamp with time zone | oui |  |  |
| `released_at` | timestamp with time zone | oui |  |  |
| `consumed_at` | timestamp with time zone | oui |  |  |
| `version` | bigint | non | 0 |  |
| `created_at` | timestamp with time zone | non | now() |  |
| `updated_at` | timestamp with time zone | non | now() |  |
| `repair_id` | uuid | oui |  |  |

| Contrainte | Type | Définition |
|---|---|---|
| `reservations_active_expires` | CHECK | `CHECK (((status <> 'ACTIVE'::text) OR (expires_at IS NOT NULL)))` |
| `reservations_confirmed_ts` | CHECK | `CHECK (((status <> ALL (ARRAY['CONFIRMED'::text, 'CONSUMED'::text])) OR (confirmed_at IS NOT NULL)))` |
| `reservations_consumed_ts` | CHECK | `CHECK (((status <> 'CONSUMED'::text) OR (consumed_at IS NOT NULL)))` |
| `reservations_one_owner_ck` | CHECK | `CHECK (((order_id IS NULL) <> (repair_id IS NULL)))` |
| `reservations_released_ts` | CHECK | `CHECK (((status <> ALL (ARRAY['RELEASED'::text, 'EXPIRED'::text])) OR (released_at IS NOT NULL)))` |
| `reservations_status_valid` | CHECK | `CHECK ((status = ANY (ARRAY['ACTIVE'::text, 'CONFIRMED'::text, 'CONSUMED'::text, 'RELEASED'::text, 'EXPIRED'::text])))` |
| `reservations_pkey` | PRIMARY KEY | `PRIMARY KEY (id)` |
| `reservations_idempotency_ref_key` | UNIQUE | `UNIQUE (idempotency_ref)` |

| Index | Définition |
|---|---|
| `reservations_active_expiry_idx` | `CREATE INDEX reservations_active_expiry_idx ON inventory.reservations USING btree (expires_at) WHERE (status = 'ACTIVE'::text)` |
| `reservations_idempotency_ref_key` | `CREATE UNIQUE INDEX reservations_idempotency_ref_key ON inventory.reservations USING btree (idempotency_ref)` |
| `reservations_live_by_repair_idx` | `CREATE INDEX reservations_live_by_repair_idx ON inventory.reservations USING btree (repair_id) WHERE ((repair_id IS NOT NULL) AND (status = ANY (ARRAY['ACTIVE'::text, 'CONFIRMED'::text])))` |
| `reservations_one_live_per_order_idx` | `CREATE UNIQUE INDEX reservations_one_live_per_order_idx ON inventory.reservations USING btree (order_id) WHERE (status = ANY (ARRAY['ACTIVE'::text, 'CONFIRMED'::text]))` |
| `reservations_order_idx` | `CREATE INDEX reservations_order_idx ON inventory.reservations USING btree (order_id)` |
| `reservations_pkey` | `CREATE UNIQUE INDEX reservations_pkey ON inventory.reservations USING btree (id)` |

### `inventory.stock` (table)

| Colonne | Type | Null | Défaut / génération | Note |
|---|---|---|---|---|
| `product_id` | integer | non |  |  |
| `warehouse_id` | bigint | non |  |  |
| `quantity_on_hand` | integer | non | 0 |  |
| `quantity_reserved` | integer | non | 0 |  |
| `reorder_threshold` | integer | non | 5 |  |
| `version` | bigint | non | 0 |  |
| `updated_at` | timestamp with time zone | non | now() |  |

| Contrainte | Type | Définition |
|---|---|---|
| `stock_product_id_check` | CHECK | `CHECK ((product_id > 0))` |
| `stock_quantity_on_hand_check` | CHECK | `CHECK ((quantity_on_hand >= 0))` |
| `stock_quantity_reserved_check` | CHECK | `CHECK ((quantity_reserved >= 0))` |
| `stock_reorder_threshold_check` | CHECK | `CHECK ((reorder_threshold >= 0))` |
| `stock_reserved_le_on_hand` | CHECK | `CHECK ((quantity_reserved <= quantity_on_hand))` |
| `stock_warehouse_id_fkey` | FOREIGN KEY (interne) | `FOREIGN KEY (warehouse_id) REFERENCES inventory.warehouses(id)` |
| `stock_pkey` | PRIMARY KEY | `PRIMARY KEY (product_id, warehouse_id)` |
| `stock_capacity_ins` | t | `TRIGGER DEFERRABLE` |
| `stock_capacity_upd` | t | `TRIGGER DEFERRABLE` |

| Index | Définition |
|---|---|
| `stock_pkey` | `CREATE UNIQUE INDEX stock_pkey ON inventory.stock USING btree (product_id, warehouse_id)` |
| `stock_warehouse_idx` | `CREATE INDEX stock_warehouse_idx ON inventory.stock USING btree (warehouse_id)` |

### `inventory.unit_events` (table)

| Colonne | Type | Null | Défaut / génération | Note |
|---|---|---|---|---|
| `id` | bigint | non | identity |  |
| `unit_id` | uuid | non |  |  |
| `event_type` | text | non |  |  |
| `from_status` | text | oui |  |  |
| `to_status` | text | non |  |  |
| `actor` | text | non |  |  |
| `detail` | jsonb | non | '{}'::jsonb |  |
| `occurred_at` | timestamp with time zone | non | now() |  |

| Contrainte | Type | Définition |
|---|---|---|
| `unit_events_unit_id_fkey` | FOREIGN KEY (interne) | `FOREIGN KEY (unit_id) REFERENCES inventory.units(id)` |
| `unit_events_pkey` | PRIMARY KEY | `PRIMARY KEY (id)` |

| Index | Définition |
|---|---|
| `unit_events_pkey` | `CREATE UNIQUE INDEX unit_events_pkey ON inventory.unit_events USING btree (id)` |
| `unit_events_unit_idx` | `CREATE INDEX unit_events_unit_idx ON inventory.unit_events USING btree (unit_id, occurred_at, id)` |

### `inventory.units` (table)

| Colonne | Type | Null | Défaut / génération | Note |
|---|---|---|---|---|
| `id` | uuid | non |  |  |
| `product_id` | integer | non |  |  |
| `warehouse_id` | bigint | non |  |  |
| `serial_number` | text | non |  |  |
| `status` | text | non | 'PENDING_QC'::text |  |
| `grade` | text | oui |  |  |
| `origin` | text | oui |  |  |
| `reservation_id` | uuid | oui |  |  |
| `installed_on` | text | oui |  |  |
| `received_at` | timestamp with time zone | non | now() |  |
| `certified_at` | timestamp with time zone | oui |  |  |
| `installed_at` | timestamp with time zone | oui |  |  |
| `version` | bigint | non | 0 |  |
| `updated_at` | timestamp with time zone | non | now() |  |

| Contrainte | Type | Définition |
|---|---|---|
| `units_grade_valid` | CHECK | `CHECK (((grade IS NULL) OR (grade = ANY (ARRAY['A'::text, 'B'::text, 'C'::text]))))` |
| `units_graded_when_certified` | CHECK | `CHECK (((status <> ALL (ARRAY['IN_STOCK'::text, 'RESERVED'::text, 'INSTALLED'::text])) OR ((grade IS NOT NULL) AND (certified_at IS NOT NULL))))` |
| `units_installed_complete` | CHECK | `CHECK (((status <> 'INSTALLED'::text) OR ((installed_on IS NOT NULL) AND (installed_at IS NOT NULL))))` |
| `units_reservation_iff_reserved` | CHECK | `CHECK ((((status = 'RESERVED'::text) = (reservation_id IS NOT NULL)) OR (status = 'INSTALLED'::text)))` |
| `units_serial_number_check` | CHECK | `CHECK ((length(btrim(serial_number)) > 0))` |
| `units_status_valid` | CHECK | `CHECK ((status = ANY (ARRAY['PENDING_QC'::text, 'IN_STOCK'::text, 'RESERVED'::text, 'INSTALLED'::text, 'REJECTED'::text])))` |
| `units_reservation_id_fkey` | FOREIGN KEY (interne) | `FOREIGN KEY (reservation_id) REFERENCES inventory.reservations(id)` |
| `units_warehouse_id_fkey` | FOREIGN KEY (interne) | `FOREIGN KEY (warehouse_id) REFERENCES inventory.warehouses(id)` |
| `units_pkey` | PRIMARY KEY | `PRIMARY KEY (id)` |
| `units_serial_number_key` | UNIQUE | `UNIQUE (serial_number)` |

| Index | Définition |
|---|---|
| `units_pkey` | `CREATE UNIQUE INDEX units_pkey ON inventory.units USING btree (id)` |
| `units_product_status_idx` | `CREATE INDEX units_product_status_idx ON inventory.units USING btree (product_id, warehouse_id, status)` |
| `units_reservation_idx` | `CREATE INDEX units_reservation_idx ON inventory.units USING btree (reservation_id) WHERE (reservation_id IS NOT NULL)` |
| `units_serial_number_key` | `CREATE UNIQUE INDEX units_serial_number_key ON inventory.units USING btree (serial_number)` |

### `inventory.warehouses` (table)

| Colonne | Type | Null | Défaut / génération | Note |
|---|---|---|---|---|
| `id` | bigint | non | identity |  |
| `code` | text | non |  |  |
| `name` | text | non |  |  |
| `location` | text | non |  |  |
| `capacity_units` | integer | non |  |  |
| `created_at` | timestamp with time zone | non | now() |  |
| `updated_at` | timestamp with time zone | non | now() |  |

| Contrainte | Type | Définition |
|---|---|---|
| `warehouses_capacity_units_check` | CHECK | `CHECK ((capacity_units > 0))` |
| `warehouses_code_check` | CHECK | `CHECK ((code = upper(code)))` |
| `warehouses_name_check` | CHECK | `CHECK ((length(btrim(name)) > 0))` |
| `warehouses_pkey` | PRIMARY KEY | `PRIMARY KEY (id)` |
| `warehouses_code_key` | UNIQUE | `UNIQUE (code)` |

| Index | Définition |
|---|---|
| `warehouses_code_key` | `CREATE UNIQUE INDEX warehouses_code_key ON inventory.warehouses USING btree (code)` |
| `warehouses_pkey` | `CREATE UNIQUE INDEX warehouses_pkey ON inventory.warehouses USING btree (id)` |

### `inventory.stock_movements` (table partitionnée)

| Colonne | Type | Null | Défaut / génération | Note |
|---|---|---|---|---|
| `id` | bigint | non | nextval('inventory.stock_movements_id_seq'::regclass) |  |
| `product_id` | integer | non |  |  |
| `warehouse_id` | bigint | non |  |  |
| `movement_type` | text | non |  |  |
| `quantity_delta` | integer | non |  |  |
| `reserved_delta` | integer | non | 0 |  |
| `reservation_id` | uuid | oui |  |  |
| `reference` | text | oui |  |  |
| `correlation_id` | text | oui |  |  |
| `occurred_at` | timestamp with time zone | non | now() |  |

| Contrainte | Type | Définition |
|---|---|---|
| `stock_movements_nonzero` | CHECK | `CHECK (((quantity_delta <> 0) OR (reserved_delta <> 0)))` |
| `stock_movements_type_valid` | CHECK | `CHECK ((movement_type = ANY (ARRAY['RECEIPT'::text, 'RESERVE'::text, 'RELEASE'::text, 'CONSUME'::text, 'ADJUSTMENT'::text, 'TRANSFER_IN'::text, 'TRANSFER_OUT'::text])))` |
| `stock_movements_stock_fk` | FOREIGN KEY (interne) | `FOREIGN KEY (product_id, warehouse_id) REFERENCES inventory.stock(product_id, warehouse_id)` |
| `stock_movements_pkey` | PRIMARY KEY | `PRIMARY KEY (id, occurred_at)` |

| Index | Définition |
|---|---|
| `stock_movements_pkey` | `CREATE UNIQUE INDEX stock_movements_pkey ON ONLY inventory.stock_movements USING btree (id, occurred_at)` |
| `stock_movements_product_idx` | `CREATE INDEX stock_movements_product_idx ON ONLY inventory.stock_movements USING btree (product_id, warehouse_id, occurred_at DESC)` |
| `stock_movements_reservation_idx` | `CREATE INDEX stock_movements_reservation_idx ON ONLY inventory.stock_movements USING btree (reservation_id) WHERE (reservation_id IS NOT NULL)` |
| `stock_movements_stream_idx` | `CREATE INDEX stock_movements_stream_idx ON ONLY inventory.stock_movements USING btree (occurred_at, id)` |

### Partitions

| Partition | Bornes |
|---|---|
| `stock_movements_default` | `DEFAULT` |
| `stock_movements_default_occurred_at_id_idx` | `` |
| `stock_movements_default_pkey` | `` |
| `stock_movements_default_product_id_warehouse_id_occurred_at_idx` | `` |
| `stock_movements_default_reservation_id_idx` | `` |
| `stock_movements_y2026m08` | `FOR VALUES FROM ('2026-08-01 00:00:00+00') TO ('2026-09-01 00:00:00+00')` |
| `stock_movements_y2026m08_occurred_at_id_idx` | `` |
| `stock_movements_y2026m08_pkey` | `` |
| `stock_movements_y2026m08_product_id_warehouse_id_occurred_a_idx` | `` |
| `stock_movements_y2026m08_reservation_id_idx` | `` |
| `stock_movements_y2026m09` | `FOR VALUES FROM ('2026-09-01 00:00:00+00') TO ('2026-10-01 00:00:00+00')` |
| `stock_movements_y2026m09_occurred_at_id_idx` | `` |
| `stock_movements_y2026m09_pkey` | `` |
| `stock_movements_y2026m09_product_id_warehouse_id_occurred_a_idx` | `` |
| `stock_movements_y2026m09_reservation_id_idx` | `` |
| `stock_movements_y2026m10` | `FOR VALUES FROM ('2026-10-01 00:00:00+00') TO ('2026-11-01 00:00:00+00')` |
| `stock_movements_y2026m10_occurred_at_id_idx` | `` |
| `stock_movements_y2026m10_pkey` | `` |
| `stock_movements_y2026m10_product_id_warehouse_id_occurred_a_idx` | `` |
| `stock_movements_y2026m10_reservation_id_idx` | `` |
| `stock_movements_y2026m11` | `FOR VALUES FROM ('2026-11-01 00:00:00+00') TO ('2026-12-01 00:00:00+00')` |
| `stock_movements_y2026m11_occurred_at_id_idx` | `` |
| `stock_movements_y2026m11_pkey` | `` |
| `stock_movements_y2026m11_product_id_warehouse_id_occurred_a_idx` | `` |
| `stock_movements_y2026m11_reservation_id_idx` | `` |
| `stock_movements_y2026m12` | `FOR VALUES FROM ('2026-12-01 00:00:00+00') TO ('2027-01-01 00:00:00+00')` |
| `stock_movements_y2026m12_occurred_at_id_idx` | `` |
| `stock_movements_y2026m12_pkey` | `` |
| `stock_movements_y2026m12_product_id_warehouse_id_occurred_a_idx` | `` |
| `stock_movements_y2026m12_reservation_id_idx` | `` |
| `stock_movements_y2027m01` | `FOR VALUES FROM ('2027-01-01 00:00:00+00') TO ('2027-02-01 00:00:00+00')` |
| `stock_movements_y2027m01_occurred_at_id_idx` | `` |
| `stock_movements_y2027m01_pkey` | `` |
| `stock_movements_y2027m01_product_id_warehouse_id_occurred_a_idx` | `` |
| `stock_movements_y2027m01_reservation_id_idx` | `` |
| `stock_movements_y2027m02` | `FOR VALUES FROM ('2027-02-01 00:00:00+00') TO ('2027-03-01 00:00:00+00')` |
| `stock_movements_y2027m02_occurred_at_id_idx` | `` |
| `stock_movements_y2027m02_pkey` | `` |
| `stock_movements_y2027m02_product_id_warehouse_id_occurred_a_idx` | `` |
| `stock_movements_y2027m02_reservation_id_idx` | `` |
| `stock_movements_y2027m03` | `FOR VALUES FROM ('2027-03-01 00:00:00+00') TO ('2027-04-01 00:00:00+00')` |
| `stock_movements_y2027m03_occurred_at_id_idx` | `` |
| `stock_movements_y2027m03_pkey` | `` |
| `stock_movements_y2027m03_product_id_warehouse_id_occurred_a_idx` | `` |
| `stock_movements_y2027m03_reservation_id_idx` | `` |
| `stock_movements_y2027m04` | `FOR VALUES FROM ('2027-04-01 00:00:00+00') TO ('2027-05-01 00:00:00+00')` |
| `stock_movements_y2027m04_occurred_at_id_idx` | `` |
| `stock_movements_y2027m04_pkey` | `` |
| `stock_movements_y2027m04_product_id_warehouse_id_occurred_a_idx` | `` |
| `stock_movements_y2027m04_reservation_id_idx` | `` |
| `stock_movements_y2027m05` | `FOR VALUES FROM ('2027-05-01 00:00:00+00') TO ('2027-06-01 00:00:00+00')` |
| `stock_movements_y2027m05_occurred_at_id_idx` | `` |
| `stock_movements_y2027m05_pkey` | `` |
| `stock_movements_y2027m05_product_id_warehouse_id_occurred_a_idx` | `` |
| `stock_movements_y2027m05_reservation_id_idx` | `` |
| `stock_movements_y2027m06` | `FOR VALUES FROM ('2027-06-01 00:00:00+00') TO ('2027-07-01 00:00:00+00')` |
| `stock_movements_y2027m06_occurred_at_id_idx` | `` |
| `stock_movements_y2027m06_pkey` | `` |
| `stock_movements_y2027m06_product_id_warehouse_id_occurred_a_idx` | `` |
| `stock_movements_y2027m06_reservation_id_idx` | `` |

### Triggers

| Table | Trigger | Définition |
|---|---|---|
| `reservations` | `reservations_release_unit` | `CREATE TRIGGER reservations_release_unit AFTER UPDATE OF status ON inventory.reservations FOR EACH ROW WHEN (((new.status = ANY (ARRAY['RELEASED'::text, 'EXPIRED'::text])) AND (old.status = ANY (ARRAY['ACTIVE'::text, 'CONFIRMED'::text])) AND (new.repair_id IS NOT NULL))) EXECUTE FUNCTION inventory.release_unit_on_reservation_end()` |
| `reservations` | `reservations_touch` | `CREATE TRIGGER reservations_touch BEFORE UPDATE ON inventory.reservations FOR EACH ROW EXECUTE FUNCTION inventory.touch_updated_at()` |
| `stock` | `stock_capacity_ins` | `CREATE CONSTRAINT TRIGGER stock_capacity_ins AFTER INSERT ON inventory.stock DEFERRABLE INITIALLY IMMEDIATE FOR EACH ROW EXECUTE FUNCTION inventory.enforce_warehouse_capacity()` |
| `stock` | `stock_capacity_upd` | `CREATE CONSTRAINT TRIGGER stock_capacity_upd AFTER UPDATE OF quantity_on_hand ON inventory.stock DEFERRABLE INITIALLY IMMEDIATE FOR EACH ROW WHEN ((new.quantity_on_hand > old.quantity_on_hand)) EXECUTE FUNCTION inventory.enforce_warehouse_capacity()` |
| `stock` | `stock_touch` | `CREATE TRIGGER stock_touch BEFORE UPDATE ON inventory.stock FOR EACH ROW EXECUTE FUNCTION inventory.touch_updated_at()` |
| `units` | `units_touch` | `CREATE TRIGGER units_touch BEFORE UPDATE ON inventory.units FOR EACH ROW EXECUTE FUNCTION inventory.touch_updated_at()` |
| `warehouses` | `warehouses_touch` | `CREATE TRIGGER warehouses_touch BEFORE UPDATE ON inventory.warehouses FOR EACH ROW EXECUTE FUNCTION inventory.touch_updated_at()` |

## Schéma PostgreSQL `payments` — payment-service

Rôles : `payments_owner / payments_svc` (propriétaire pour les migrations / exécution limitée).

### `payments.idempotency_keys` (table)

| Colonne | Type | Null | Défaut / génération | Note |
|---|---|---|---|---|
| `scope` | text | non |  |  |
| `actor` | text | non |  |  |
| `idem_key` | text | non |  |  |
| `request_hash` | character(64) | non |  |  |
| `state` | text | non |  |  |
| `response_status` | integer | oui |  |  |
| `response_body` | jsonb | oui |  |  |
| `created_at` | timestamp with time zone | non | now() |  |
| `expires_at` | timestamp with time zone | non |  |  |

| Contrainte | Type | Définition |
|---|---|---|
| `idem_completed_has_status` | CHECK | `CHECK (((state <> 'COMPLETED'::text) OR (response_status IS NOT NULL)))` |
| `idempotency_keys_state_check` | CHECK | `CHECK ((state = ANY (ARRAY['IN_PROGRESS'::text, 'COMPLETED'::text])))` |
| `idempotency_keys_pkey` | PRIMARY KEY | `PRIMARY KEY (scope, actor, idem_key)` |

| Index | Définition |
|---|---|
| `idempotency_expires_idx` | `CREATE INDEX idempotency_expires_idx ON payments.idempotency_keys USING btree (expires_at)` |
| `idempotency_keys_pkey` | `CREATE UNIQUE INDEX idempotency_keys_pkey ON payments.idempotency_keys USING btree (scope, actor, idem_key)` |

### `payments.outbox_events` (table)

| Colonne | Type | Null | Défaut / génération | Note |
|---|---|---|---|---|
| `event_id` | uuid | non |  |  |
| `event_type` | text | non |  |  |
| `schema_version` | integer | non |  |  |
| `aggregate_type` | text | non |  |  |
| `aggregate_id` | text | non |  |  |
| `correlation_id` | text | non |  |  |
| `occurred_at` | timestamp with time zone | non |  |  |
| `payload` | jsonb | non |  |  |
| `created_at` | timestamp with time zone | non | now() |  |
| `published_at` | timestamp with time zone | oui |  |  |
| `publish_attempts` | integer | non | 0 |  |

| Contrainte | Type | Définition |
|---|---|---|
| `outbox_events_schema_version_check` | CHECK | `CHECK ((schema_version >= 1))` |
| `outbox_events_pkey` | PRIMARY KEY | `PRIMARY KEY (event_id)` |

| Index | Définition |
|---|---|
| `outbox_events_pkey` | `CREATE UNIQUE INDEX outbox_events_pkey ON payments.outbox_events USING btree (event_id)` |
| `outbox_unpublished_idx` | `CREATE INDEX outbox_unpublished_idx ON payments.outbox_events USING btree (occurred_at, event_id) WHERE (published_at IS NULL)` |

### `payments.payment_attempts` (table)

| Colonne | Type | Null | Défaut / génération | Note |
|---|---|---|---|---|
| `id` | uuid | non |  |  |
| `payment_id` | uuid | non |  |  |
| `attempt_no` | integer | non |  |  |
| `idem_key` | text | non |  |  |
| `is_business_retry` | boolean | non | false |  |
| `status` | text | non | 'PENDING'::text |  |
| `provider_reference` | text | oui |  |  |
| `decline_reason` | text | oui |  |  |
| `requested_at` | timestamp with time zone | non | now() |  |
| `completed_at` | timestamp with time zone | oui |  |  |

| Contrainte | Type | Définition |
|---|---|---|
| `payment_attempts_attempt_no_check` | CHECK | `CHECK ((attempt_no >= 1))` |
| `payment_attempts_declined_reason` | CHECK | `CHECK (((status <> 'DECLINED'::text) OR (decline_reason IS NOT NULL)))` |
| `payment_attempts_retry_flag` | CHECK | `CHECK (((attempt_no > 1) OR (NOT is_business_retry)))` |
| `payment_attempts_status_valid` | CHECK | `CHECK ((status = ANY (ARRAY['PENDING'::text, 'SUCCEEDED'::text, 'DECLINED'::text, 'UNKNOWN'::text])))` |
| `payment_attempts_payment_id_fkey` | FOREIGN KEY (interne) | `FOREIGN KEY (payment_id) REFERENCES payments.payments(id)` |
| `payment_attempts_pkey` | PRIMARY KEY | `PRIMARY KEY (id)` |
| `payment_attempts_idem_key` | UNIQUE | `UNIQUE (payment_id, idem_key)` |
| `payment_attempts_no_key` | UNIQUE | `UNIQUE (payment_id, attempt_no)` |

| Index | Définition |
|---|---|
| `payment_attempts_idem_key` | `CREATE UNIQUE INDEX payment_attempts_idem_key ON payments.payment_attempts USING btree (payment_id, idem_key)` |
| `payment_attempts_no_key` | `CREATE UNIQUE INDEX payment_attempts_no_key ON payments.payment_attempts USING btree (payment_id, attempt_no)` |
| `payment_attempts_one_success_idx` | `CREATE UNIQUE INDEX payment_attempts_one_success_idx ON payments.payment_attempts USING btree (payment_id) WHERE (status = 'SUCCEEDED'::text)` |
| `payment_attempts_pkey` | `CREATE UNIQUE INDEX payment_attempts_pkey ON payments.payment_attempts USING btree (id)` |

### `payments.payments` (table)

| Colonne | Type | Null | Défaut / génération | Note |
|---|---|---|---|---|
| `id` | uuid | non |  |  |
| `order_id` | bigint | non |  |  |
| `amount_cents` | bigint | non |  |  |
| `currency` | character(3) | non | 'EUR'::bpchar |  |
| `status` | text | non | 'PENDING'::text |  |
| `provider` | text | non | 'SIMULATED'::text |  |
| `provider_reference` | text | oui |  | Simulé : SIM-… ; Stripe : identifiant de l'intention de paiement (pi_…) une fois le paiement réussi. |
| `version` | bigint | non | 0 |  |
| `created_at` | timestamp with time zone | non | now() |  |
| `updated_at` | timestamp with time zone | non | now() |  |
| `refunded_at` | timestamp with time zone | oui |  |  |
| `refund_reference` | text | oui |  |  |
| `refund_reason` | text | oui |  | Code technique du motif (ex. ORDER_CANCELLED) ; le motif détaillé du client reste dans orders.shipments. |
| `checkout_session_id` | text | oui |  | Identifiant de la session de paiement chez le fournisseur (cs_test_…) ; vide pour le paiement simulé. |
| `checkout_url` | text | oui |  |  |
| `checkout_expires_at` | timestamp with time zone | oui |  |  |

| Contrainte | Type | Définition |
|---|---|---|
| `payments_amount_cents_check` | CHECK | `CHECK ((amount_cents > 0))` |
| `payments_checkout_complete` | CHECK | `CHECK (((checkout_session_id IS NULL) = ((checkout_url IS NULL) AND (checkout_expires_at IS NULL))))` |
| `payments_currency_check` | CHECK | `CHECK (((currency)::text = upper((currency)::text)))` |
| `payments_provider_valid` | CHECK | `CHECK ((provider = ANY (ARRAY['SIMULATED'::text, 'STRIPE'::text])))` |
| `payments_refund_complete` | CHECK | `CHECK (((status = 'REFUNDED'::text) = ((refunded_at IS NOT NULL) AND (refund_reference IS NOT NULL))))` |
| `payments_status_valid` | CHECK | `CHECK ((status = ANY (ARRAY['PENDING'::text, 'SUCCEEDED'::text, 'DECLINED'::text, 'UNKNOWN'::text, 'REFUNDED'::text])))` |
| `payments_succeeded_has_reference` | CHECK | `CHECK (((status <> 'SUCCEEDED'::text) OR (provider_reference IS NOT NULL)))` |
| `payments_pkey` | PRIMARY KEY | `PRIMARY KEY (id)` |
| `payments_checkout_session_id_key` | UNIQUE | `UNIQUE (checkout_session_id)` |
| `payments_order_id_key` | UNIQUE | `UNIQUE (order_id)` |
| `payments_provider_reference_key` | UNIQUE | `UNIQUE (provider_reference)` |
| `payments_refund_reference_key` | UNIQUE | `UNIQUE (refund_reference)` |

| Index | Définition |
|---|---|
| `payments_checkout_session_id_key` | `CREATE UNIQUE INDEX payments_checkout_session_id_key ON payments.payments USING btree (checkout_session_id)` |
| `payments_order_id_key` | `CREATE UNIQUE INDEX payments_order_id_key ON payments.payments USING btree (order_id)` |
| `payments_pkey` | `CREATE UNIQUE INDEX payments_pkey ON payments.payments USING btree (id)` |
| `payments_provider_reference_key` | `CREATE UNIQUE INDEX payments_provider_reference_key ON payments.payments USING btree (provider_reference)` |
| `payments_refund_reference_key` | `CREATE UNIQUE INDEX payments_refund_reference_key ON payments.payments USING btree (refund_reference)` |
| `payments_status_created_idx` | `CREATE INDEX payments_status_created_idx ON payments.payments USING btree (status, created_at DESC)` |

### Triggers

| Table | Trigger | Définition |
|---|---|---|
| `payments` | `payments_touch` | `CREATE TRIGGER payments_touch BEFORE UPDATE ON payments.payments FOR EACH ROW EXECUTE FUNCTION payments.touch_updated_at()` |

## Schéma PostgreSQL `analytics` — insights-service (écrit par le pipeline Spark)

Rôles : `analytics_owner / analytics_writer (pipeline) / insights_svc (lecture seule)` (propriétaire pour les migrations / exécution limitée).

### `analytics.alert_engine_comparison` (vue)

| Colonne | Type | Null | Défaut / génération | Note |
|---|---|---|---|---|
| `alert_type` | text | oui |  |  |
| `alert_key` | text | oui |  |  |
| `owner_engine` | text | oui |  |  |
| `owner_active` | boolean | oui |  |  |
| `shadow_active` | boolean | oui |  |  |
| `owner_severity` | text | oui |  |  |
| `shadow_severity` | text | oui |  |  |
| `agreement` | text | oui |  |  |

### `analytics.alert_events` (table)

Historique ajout seulement : transitions de la condition, actions humaines, commentaires, rappels.

| Colonne | Type | Null | Défaut / génération | Note |
|---|---|---|---|---|
| `id` | bigint | non | identity |  |
| `incident_id` | bigint | non |  |  |
| `kind` | text | non |  |  |
| `actor` | text | non |  |  |
| `actor_role` | text | non |  |  |
| `comment` | text | oui |  |  |
| `detail` | jsonb | non | '{}'::jsonb |  |
| `occurred_at` | timestamp with time zone | non | now() |  |

| Contrainte | Type | Définition |
|---|---|---|
| `alert_events_comment_check` | CHECK | `CHECK (((comment IS NULL) OR (length(comment) <= 500)))` |
| `alert_events_kind_check` | CHECK | `CHECK ((kind = ANY (ARRAY['OPENED'::text, 'OCCURRENCE'::text, 'SEVERITY_CHANGED'::text, 'ACKNOWLEDGED'::text, 'ASSIGNED'::text, 'COMMENTED'::text, 'DEFERRED'::text, 'DISMISSED'::text, 'RESOLVED'::text, 'REMINDER'::text])))` |
| `alert_events_incident_id_fkey` | FOREIGN KEY (interne) | `FOREIGN KEY (incident_id) REFERENCES analytics.alert_incidents(id)` |
| `alert_events_pkey` | PRIMARY KEY | `PRIMARY KEY (id)` |

| Index | Définition |
|---|---|
| `alert_events_incident_idx` | `CREATE INDEX alert_events_incident_idx ON analytics.alert_events USING btree (incident_id, occurred_at, id)` |
| `alert_events_pkey` | `CREATE UNIQUE INDEX alert_events_pkey ON analytics.alert_events USING btree (id)` |

### `analytics.alert_incidents` (table)

Un incident par apparition d'une condition d'alerte : condition active/résolue (moteur) et traitement humain (équipe), jamais confondus.

| Colonne | Type | Null | Défaut / génération | Note |
|---|---|---|---|---|
| `id` | bigint | non | identity |  |
| `alert_key` | text | non |  |  |
| `alert_type` | text | non |  |  |
| `severity` | text | non |  |  |
| `subject` | text | oui |  |  |
| `message` | text | non |  |  |
| `engine` | text | non | 'SPARK'::text |  |
| `event_time` | timestamp with time zone | non |  |  |
| `opened_at` | timestamp with time zone | non | now() |  |
| `last_occurrence_at` | timestamp with time zone | non | now() |  |
| `occurrences` | integer | non | 1 |  |
| `resolved_at` | timestamp with time zone | oui |  |  |
| `handling_state` | text | non | 'UNACKNOWLEDGED'::text |  |
| `assignee` | text | oui |  |  |
| `team` | text | oui |  |  |
| `deferred_until` | timestamp with time zone | oui |  |  |
| `dismissed_at` | timestamp with time zone | oui |  |  |
| `dismissed_by` | text | oui |  |  |
| `dismissed_reason` | text | oui |  |  |
| `dismissed_while_active` | boolean | non | false |  |
| `reminders_sent` | integer | non | 0 |  |
| `last_reminder_at` | timestamp with time zone | oui |  |  |
| `version` | bigint | non | 0 |  |

| Contrainte | Type | Définition |
|---|---|---|
| `alert_incidents_alert_type_check` | CHECK | `CHECK ((alert_type = ANY (ARRAY['LOW_STOCK'::text, 'WAREHOUSE_SATURATION'::text, 'PAYMENT_FAILURE'::text, 'ORDER_SPIKE'::text, 'CART_ABANDONED'::text])))` |
| `alert_incidents_assigned_has_owner` | CHECK | `CHECK (((handling_state <> 'ASSIGNED'::text) OR ((assignee IS NOT NULL) OR (team IS NOT NULL))))` |
| `alert_incidents_deferred_has_date` | CHECK | `CHECK (((handling_state <> 'DEFERRED'::text) OR (deferred_until IS NOT NULL)))` |
| `alert_incidents_dismissal_complete` | CHECK | `CHECK ((((dismissed_at IS NULL) = (dismissed_by IS NULL)) AND ((dismissed_at IS NULL) = (dismissed_reason IS NULL))))` |
| `alert_incidents_dismissed_reason_check` | CHECK | `CHECK (((dismissed_reason IS NULL) OR ((length(dismissed_reason) >= 1) AND (length(dismissed_reason) <= 300))))` |
| `alert_incidents_engine_check` | CHECK | `CHECK ((engine = ANY (ARRAY['SPARK'::text, 'FLINK'::text])))` |
| `alert_incidents_handling_state_check` | CHECK | `CHECK ((handling_state = ANY (ARRAY['UNACKNOWLEDGED'::text, 'ACKNOWLEDGED'::text, 'ASSIGNED'::text, 'DEFERRED'::text])))` |
| `alert_incidents_occurrences_check` | CHECK | `CHECK ((occurrences >= 1))` |
| `alert_incidents_reminders_sent_check` | CHECK | `CHECK ((reminders_sent >= 0))` |
| `alert_incidents_severity_check` | CHECK | `CHECK ((severity = ANY (ARRAY['INFO'::text, 'WARNING'::text, 'CRITICAL'::text])))` |
| `alert_incidents_pkey` | PRIMARY KEY | `PRIMARY KEY (id)` |

| Index | Définition |
|---|---|
| `alert_incidents_one_open_idx` | `CREATE UNIQUE INDEX alert_incidents_one_open_idx ON analytics.alert_incidents USING btree (alert_key) WHERE (resolved_at IS NULL)` |
| `alert_incidents_opened_idx` | `CREATE INDEX alert_incidents_opened_idx ON analytics.alert_incidents USING btree (opened_at DESC)` |
| `alert_incidents_pkey` | `CREATE UNIQUE INDEX alert_incidents_pkey ON analytics.alert_incidents USING btree (id)` |
| `alert_incidents_state_idx` | `CREATE INDEX alert_incidents_state_idx ON analytics.alert_incidents USING btree (handling_state, resolved_at)` |

### `analytics.alert_rule_engine_changes` (table)

| Colonne | Type | Null | Défaut / génération | Note |
|---|---|---|---|---|
| `id` | bigint | non | identity |  |
| `alert_type` | text | non |  |  |
| `from_engine` | text | non |  |  |
| `to_engine` | text | non |  |  |
| `changed_at` | timestamp with time zone | non | now() |  |
| `changed_by` | text | non |  |  |
| `reason` | text | non |  |  |

| Contrainte | Type | Définition |
|---|---|---|
| `alert_rule_engine_changes_pkey` | PRIMARY KEY | `PRIMARY KEY (id)` |

| Index | Définition |
|---|---|
| `alert_rule_engine_changes_pkey` | `CREATE UNIQUE INDEX alert_rule_engine_changes_pkey ON analytics.alert_rule_engine_changes USING btree (id)` |

### `analytics.alert_rule_engines` (table)

| Colonne | Type | Null | Défaut / génération | Note |
|---|---|---|---|---|
| `alert_type` | text | non |  |  |
| `owner_engine` | text | non | 'SPARK'::text |  |
| `changed_at` | timestamp with time zone | non | now() |  |
| `changed_by` | text | non | 'migration'::text |  |
| `reason` | text | oui |  |  |

| Contrainte | Type | Définition |
|---|---|---|
| `alert_rule_engines_alert_type_check` | CHECK | `CHECK ((alert_type = ANY (ARRAY['LOW_STOCK'::text, 'WAREHOUSE_SATURATION'::text, 'PAYMENT_FAILURE'::text, 'ORDER_SPIKE'::text, 'CART_ABANDONED'::text])))` |
| `alert_rule_engines_owner_engine_check` | CHECK | `CHECK ((owner_engine = ANY (ARRAY['SPARK'::text, 'FLINK'::text])))` |
| `alert_rule_engines_pkey` | PRIMARY KEY | `PRIMARY KEY (alert_type)` |

| Index | Définition |
|---|---|
| `alert_rule_engines_pkey` | `CREATE UNIQUE INDEX alert_rule_engines_pkey ON analytics.alert_rule_engines USING btree (alert_type)` |

### `analytics.alert_rule_ownership` (table)

| Colonne | Type | Null | Défaut / génération | Note |
|---|---|---|---|---|
| `alert_type` | text | non |  |  |
| `responsible_team` | text | non |  |  |
| `eligible_engines` | text[] | non |  |  |
| `fallback_engine` | text | non |  |  |
| `rationale` | text | non |  |  |
| `decided_by` | text | non |  |  |
| `decided_at` | timestamp with time zone | non | now() |  |

| Contrainte | Type | Définition |
|---|---|---|
| `alert_rule_ownership_check` | CHECK | `CHECK ((fallback_engine = ANY (eligible_engines)))` |
| `alert_rule_ownership_decided_by_check` | CHECK | `CHECK ((btrim(decided_by) <> ''::text))` |
| `alert_rule_ownership_eligible_engines_check` | CHECK | `CHECK (((cardinality(eligible_engines) >= 1) AND (eligible_engines <@ ARRAY['SPARK'::text, 'FLINK'::text])))` |
| `alert_rule_ownership_fallback_engine_check` | CHECK | `CHECK ((fallback_engine = ANY (ARRAY['SPARK'::text, 'FLINK'::text])))` |
| `alert_rule_ownership_rationale_check` | CHECK | `CHECK ((btrim(rationale) <> ''::text))` |
| `alert_rule_ownership_responsible_team_check` | CHECK | `CHECK ((responsible_team = ANY (ARRAY['logistics'::text, 'admin'::text, 'catalog_manager'::text, 'analyst'::text, 'sales'::text])))` |
| `alert_rule_ownership_alert_type_fkey` | FOREIGN KEY (interne) | `FOREIGN KEY (alert_type) REFERENCES analytics.alert_rule_engines(alert_type)` |
| `alert_rule_ownership_pkey` | PRIMARY KEY | `PRIMARY KEY (alert_type)` |

| Index | Définition |
|---|---|
| `alert_rule_ownership_pkey` | `CREATE UNIQUE INDEX alert_rule_ownership_pkey ON analytics.alert_rule_ownership USING btree (alert_type)` |

### `analytics.alert_subscriptions` (table)

Correspondance équipe -> adresse -> types et sévérité minimale ; seules des adresses validées et fournies, jamais « tous les utilisateurs ».

| Colonne | Type | Null | Défaut / génération | Note |
|---|---|---|---|---|
| `id` | bigint | non | identity |  |
| `team` | text | non |  |  |
| `email` | text | non |  |  |
| `alert_types` | text[] | oui |  |  |
| `min_severity` | text | non | 'WARNING'::text |  |
| `notify_resolution` | boolean | non | true |  |
| `remind_after_min` | integer | oui |  |  |
| `active` | boolean | non | true |  |
| `is_synthetic` | boolean | non | false |  |
| `created_by` | text | non |  |  |
| `created_at` | timestamp with time zone | non | now() |  |

| Contrainte | Type | Définition |
|---|---|---|
| `alert_subscriptions_email_check` | CHECK | `CHECK (((email ~* '^[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}$'::text) AND (length(email) <= 200)))` |
| `alert_subscriptions_min_severity_check` | CHECK | `CHECK ((min_severity = ANY (ARRAY['INFO'::text, 'WARNING'::text, 'CRITICAL'::text])))` |
| `alert_subscriptions_remind_after_min_check` | CHECK | `CHECK (((remind_after_min IS NULL) OR ((remind_after_min >= 5) AND (remind_after_min <= 1440))))` |
| `alert_subscriptions_team_check` | CHECK | `CHECK ((team = ANY (ARRAY['logistics'::text, 'admin'::text, 'catalog_manager'::text, 'analyst'::text, 'sales'::text])))` |
| `alert_subscriptions_types_valid` | CHECK | `CHECK (((alert_types IS NULL) OR (alert_types <@ ARRAY['LOW_STOCK'::text, 'WAREHOUSE_SATURATION'::text, 'PAYMENT_FAILURE'::text, 'ORDER_SPIKE'::text, 'CART_ABANDONED'::text])))` |
| `alert_subscriptions_pkey` | PRIMARY KEY | `PRIMARY KEY (id)` |
| `alert_subscriptions_team_email_key` | UNIQUE | `UNIQUE (team, email)` |

| Index | Définition |
|---|---|
| `alert_subscriptions_pkey` | `CREATE UNIQUE INDEX alert_subscriptions_pkey ON analytics.alert_subscriptions USING btree (id)` |
| `alert_subscriptions_team_email_key` | `CREATE UNIQUE INDEX alert_subscriptions_team_email_key ON analytics.alert_subscriptions USING btree (team, email)` |

### `analytics.alerts` (table)

Alertes calculées par le pipeline ; active=false quand la condition a disparu.

| Colonne | Type | Null | Défaut / génération | Note |
|---|---|---|---|---|
| `alert_key` | text | non |  |  |
| `alert_type` | text | non |  |  |
| `severity` | text | non |  |  |
| `subject` | text | oui |  |  |
| `message` | text | non |  |  |
| `raised_at` | timestamp with time zone | non |  |  |
| `last_seen_at` | timestamp with time zone | non | now() |  |
| `active` | boolean | non | true |  |

| Contrainte | Type | Définition |
|---|---|---|
| `alerts_alert_type_check` | CHECK | `CHECK ((alert_type = ANY (ARRAY['LOW_STOCK'::text, 'WAREHOUSE_SATURATION'::text, 'PAYMENT_FAILURE'::text, 'ORDER_SPIKE'::text, 'CART_ABANDONED'::text])))` |
| `alerts_severity_check` | CHECK | `CHECK ((severity = ANY (ARRAY['INFO'::text, 'WARNING'::text, 'CRITICAL'::text])))` |
| `alerts_pkey` | PRIMARY KEY | `PRIMARY KEY (alert_key)` |

| Index | Définition |
|---|---|
| `alerts_active_idx` | `CREATE INDEX alerts_active_idx ON analytics.alerts USING btree (raised_at DESC) WHERE active` |
| `alerts_pkey` | `CREATE UNIQUE INDEX alerts_pkey ON analytics.alerts USING btree (alert_key)` |

### `analytics.alerts_shadow` (table)

| Colonne | Type | Null | Défaut / génération | Note |
|---|---|---|---|---|
| `engine` | text | non |  |  |
| `alert_key` | text | non |  |  |
| `alert_type` | text | non |  |  |
| `severity` | text | non |  |  |
| `subject` | text | oui |  |  |
| `message` | text | non |  |  |
| `raised_at` | timestamp with time zone | non |  |  |
| `first_seen_at` | timestamp with time zone | non | now() |  |
| `last_seen_at` | timestamp with time zone | non | now() |  |
| `active` | boolean | non | true |  |

| Contrainte | Type | Définition |
|---|---|---|
| `alerts_shadow_alert_type_check` | CHECK | `CHECK ((alert_type = ANY (ARRAY['LOW_STOCK'::text, 'WAREHOUSE_SATURATION'::text, 'PAYMENT_FAILURE'::text, 'ORDER_SPIKE'::text, 'CART_ABANDONED'::text])))` |
| `alerts_shadow_engine_check` | CHECK | `CHECK ((engine = ANY (ARRAY['SPARK'::text, 'FLINK'::text])))` |
| `alerts_shadow_severity_check` | CHECK | `CHECK ((severity = ANY (ARRAY['INFO'::text, 'WARNING'::text, 'CRITICAL'::text])))` |
| `alerts_shadow_pkey` | PRIMARY KEY | `PRIMARY KEY (engine, alert_key)` |

| Index | Définition |
|---|---|
| `alerts_shadow_pkey` | `CREATE UNIQUE INDEX alerts_shadow_pkey ON analytics.alerts_shadow USING btree (engine, alert_key)` |
| `alerts_shadow_type_idx` | `CREATE INDEX alerts_shadow_type_idx ON analytics.alerts_shadow USING btree (alert_type, engine)` |

### `analytics.curated_progress` (table)

Front de progression du traitement (raw -> curated/quarantaine) : monotone (GREATEST), donc idempotent si un lot est rejoué. Le snapshot de stock l'exige avant de publier.

| Colonne | Type | Null | Défaut / génération | Note |
|---|---|---|---|---|
| `topic` | text | non |  |  |
| `partition_id` | integer | non |  |  |
| `next_offset` | bigint | non |  |  |
| `updated_at` | timestamp with time zone | non | now() |  |

| Contrainte | Type | Définition |
|---|---|---|
| `curated_progress_next_offset_check` | CHECK | `CHECK ((next_offset >= 0))` |
| `curated_progress_partition_id_check` | CHECK | `CHECK ((partition_id >= 0))` |
| `curated_progress_pkey` | PRIMARY KEY | `PRIMARY KEY (topic, partition_id)` |

| Index | Définition |
|---|---|
| `curated_progress_pkey` | `CREATE UNIQUE INDEX curated_progress_pkey ON analytics.curated_progress USING btree (topic, partition_id)` |

### `analytics.ingest_gaps` (table)

Messages jamais archivés dans raw car supprimés de Kafka avant lecture : irrécupérables depuis ce lac.

| Colonne | Type | Null | Défaut / génération | Note |
|---|---|---|---|---|
| `id` | bigint | non | identity |  |
| `topic` | text | non |  |  |
| `partition_id` | integer | non |  |  |
| `expected_offset` | bigint | oui |  |  |
| `first_available` | bigint | non |  |  |
| `lost_messages` | bigint | non |  |  |
| `detected_at` | timestamp with time zone | non | now() |  |
| `accepted` | boolean | non | false |  |
| `note` | text | oui |  |  |

| Contrainte | Type | Définition |
|---|---|---|
| `ingest_gaps_lost_messages_check` | CHECK | `CHECK ((lost_messages > 0))` |
| `ingest_gaps_pkey` | PRIMARY KEY | `PRIMARY KEY (id)` |

| Index | Définition |
|---|---|
| `ingest_gaps_pkey` | `CREATE UNIQUE INDEX ingest_gaps_pkey ON analytics.ingest_gaps USING btree (id)` |

### `analytics.ingest_offsets` (table)

Prochain offset à ingérer par partition ; monotone (upsert GREATEST) donc idempotent si un lot est rejoué.

| Colonne | Type | Null | Défaut / génération | Note |
|---|---|---|---|---|
| `topic` | text | non |  |  |
| `partition_id` | integer | non |  |  |
| `next_offset` | bigint | non |  |  |
| `updated_at` | timestamp with time zone | non | now() |  |

| Contrainte | Type | Définition |
|---|---|---|
| `ingest_offsets_next_offset_check` | CHECK | `CHECK ((next_offset >= 0))` |
| `ingest_offsets_partition_id_check` | CHECK | `CHECK ((partition_id >= 0))` |
| `ingest_offsets_pkey` | PRIMARY KEY | `PRIMARY KEY (topic, partition_id)` |

| Index | Définition |
|---|---|
| `ingest_offsets_pkey` | `CREATE UNIQUE INDEX ingest_offsets_pkey ON analytics.ingest_offsets USING btree (topic, partition_id)` |

### `analytics.notification_outbox` (table)

File durable des e-mails à émettre : écrite dans la transaction du moteur, vidée par le worker. SMTP seul ne garantit pas la réception : UNCERTAIN = acceptation incertaine (doublon possible, signalé).

| Colonne | Type | Null | Défaut / génération | Note |
|---|---|---|---|---|
| `id` | bigint | non | identity |  |
| `notification_key` | text | non |  |  |
| `incident_id` | bigint | non |  |  |
| `subscription_id` | bigint | non |  |  |
| `transition` | text | non |  |  |
| `channel` | text | non | 'EMAIL'::text |  |
| `recipient` | text | non |  |  |
| `status` | text | non | 'PENDING'::text |  |
| `attempts` | integer | non | 0 |  |
| `next_attempt_at` | timestamp with time zone | non | now() |  |
| `last_error` | text | oui |  |  |
| `transport` | text | oui |  |  |
| `created_at` | timestamp with time zone | non | now() |  |
| `sending_since` | timestamp with time zone | oui |  |  |
| `sent_at` | timestamp with time zone | oui |  |  |

| Contrainte | Type | Définition |
|---|---|---|
| `notification_outbox_attempts_check` | CHECK | `CHECK ((attempts >= 0))` |
| `notification_outbox_channel_check` | CHECK | `CHECK ((channel = 'EMAIL'::text))` |
| `notification_outbox_status_check` | CHECK | `CHECK ((status = ANY (ARRAY['PENDING'::text, 'SENDING'::text, 'SENT'::text, 'FAILED'::text, 'UNCERTAIN'::text, 'SKIPPED'::text])))` |
| `notification_outbox_transition_check` | CHECK | `CHECK ((transition = ANY (ARRAY['OPENED'::text, 'RESOLVED'::text, 'REMINDER'::text])))` |
| `notification_outbox_incident_id_fkey` | FOREIGN KEY (interne) | `FOREIGN KEY (incident_id) REFERENCES analytics.alert_incidents(id)` |
| `notification_outbox_subscription_id_fkey` | FOREIGN KEY (interne) | `FOREIGN KEY (subscription_id) REFERENCES analytics.alert_subscriptions(id)` |
| `notification_outbox_pkey` | PRIMARY KEY | `PRIMARY KEY (id)` |
| `notification_outbox_notification_key_key` | UNIQUE | `UNIQUE (notification_key)` |

| Index | Définition |
|---|---|
| `notification_outbox_due_idx` | `CREATE INDEX notification_outbox_due_idx ON analytics.notification_outbox USING btree (next_attempt_at) WHERE (status = ANY (ARRAY['PENDING'::text, 'UNCERTAIN'::text]))` |
| `notification_outbox_notification_key_key` | `CREATE UNIQUE INDEX notification_outbox_notification_key_key ON analytics.notification_outbox USING btree (notification_key)` |
| `notification_outbox_pkey` | `CREATE UNIQUE INDEX notification_outbox_pkey ON analytics.notification_outbox USING btree (id)` |

### `analytics.payments_by_minute` (table)

| Colonne | Type | Null | Défaut / génération | Note |
|---|---|---|---|---|
| `window_start` | timestamp with time zone | non |  |  |
| `succeeded` | integer | non |  |  |
| `declined` | integer | non |  |  |
| `succeeded_cents` | bigint | non |  |  |
| `updated_at` | timestamp with time zone | non | now() |  |

| Contrainte | Type | Définition |
|---|---|---|
| `payments_by_minute_declined_check` | CHECK | `CHECK ((declined >= 0))` |
| `payments_by_minute_succeeded_cents_check` | CHECK | `CHECK ((succeeded_cents >= 0))` |
| `payments_by_minute_succeeded_check` | CHECK | `CHECK ((succeeded >= 0))` |
| `payments_by_minute_pkey` | PRIMARY KEY | `PRIMARY KEY (window_start)` |

| Index | Définition |
|---|---|
| `payments_by_minute_pkey` | `CREATE UNIQUE INDEX payments_by_minute_pkey ON analytics.payments_by_minute USING btree (window_start)` |

### `analytics.pipeline_generation` (table)

| Colonne | Type | Null | Défaut / génération | Note |
|---|---|---|---|---|
| `id` | integer | non |  |  |
| `generation` | text | non |  |  |
| `started_at` | timestamp with time zone | non | now() |  |

| Contrainte | Type | Définition |
|---|---|---|
| `pipeline_generation_id_check` | CHECK | `CHECK ((id = 1))` |
| `pipeline_generation_pkey` | PRIMARY KEY | `PRIMARY KEY (id)` |

| Index | Définition |
|---|---|
| `pipeline_generation_pkey` | `CREATE UNIQUE INDEX pipeline_generation_pkey ON analytics.pipeline_generation USING btree (id)` |

### `analytics.pipeline_status` (table)

Dernier lot traité par chaque requête de streaming : fraîcheur et compteurs (valides, invalides, doublons, retards).

| Colonne | Type | Null | Défaut / génération | Note |
|---|---|---|---|---|
| `pipeline` | text | non |  |  |
| `last_batch_id` | bigint | non |  |  |
| `last_event_time` | timestamp with time zone | oui |  |  |
| `processed_at` | timestamp with time zone | non | now() |  |
| `events_valid` | bigint | non | 0 |  |
| `events_invalid` | bigint | non | 0 |  |
| `events_duplicate` | bigint | non | 0 |  |
| `events_late` | bigint | non | 0 |  |
| `heartbeat_at` | timestamp with time zone | oui |  | Dernier signe de vie de la requête (listener Spark) ; last_batch_id = -1 tant qu'aucun lot n'a traité de données. |

| Contrainte | Type | Définition |
|---|---|---|
| `pipeline_status_pkey` | PRIMARY KEY | `PRIMARY KEY (pipeline)` |

| Index | Définition |
|---|---|
| `pipeline_status_pkey` | `CREATE UNIQUE INDEX pipeline_status_pkey ON analytics.pipeline_status USING btree (pipeline)` |

### `analytics.sales_by_minute` (table)

Commandes créées par minute (temps événementiel UTC), issues des événements order.created dédupliqués.

| Colonne | Type | Null | Défaut / génération | Note |
|---|---|---|---|---|
| `window_start` | timestamp with time zone | non |  |  |
| `orders` | integer | non |  |  |
| `revenue_cents` | bigint | non |  |  |
| `items` | integer | non |  |  |
| `updated_at` | timestamp with time zone | non | now() |  |

| Contrainte | Type | Définition |
|---|---|---|
| `sales_by_minute_items_check` | CHECK | `CHECK ((items >= 0))` |
| `sales_by_minute_orders_check` | CHECK | `CHECK ((orders >= 0))` |
| `sales_by_minute_revenue_cents_check` | CHECK | `CHECK ((revenue_cents >= 0))` |
| `sales_by_minute_pkey` | PRIMARY KEY | `PRIMARY KEY (window_start)` |

| Index | Définition |
|---|---|
| `sales_by_minute_pkey` | `CREATE UNIQUE INDEX sales_by_minute_pkey ON analytics.sales_by_minute USING btree (window_start)` |

### `analytics.stock_levels` (table)

Stock reconstruit depuis les deltas stock.movement ; available = on_hand - reserved (colonne générée).

| Colonne | Type | Null | Défaut / génération | Note |
|---|---|---|---|---|
| `product_id` | integer | non |  |  |
| `warehouse_id` | bigint | non |  |  |
| `on_hand` | integer | non |  |  |
| `reserved` | integer | non |  |  |
| `available` | integer | oui | généré : (on_hand - reserved) |  |
| `last_event_at` | timestamp with time zone | non |  |  |
| `updated_at` | timestamp with time zone | non | now() |  |

| Contrainte | Type | Définition |
|---|---|---|
| `stock_levels_pkey` | PRIMARY KEY | `PRIMARY KEY (product_id, warehouse_id)` |

| Index | Définition |
|---|---|
| `stock_levels_pkey` | `CREATE UNIQUE INDEX stock_levels_pkey ON analytics.stock_levels USING btree (product_id, warehouse_id)` |

### `analytics.stock_snapshot` (table)

| Colonne | Type | Null | Défaut / génération | Note |
|---|---|---|---|---|
| `product_id` | bigint | non |  |  |
| `warehouse_id` | bigint | non |  |  |
| `on_hand` | bigint | non |  |  |
| `reserved` | bigint | non |  |  |
| `last_event_at` | timestamp with time zone | non |  |  |

| Contrainte | Type | Définition |
|---|---|---|
| `stock_snapshot_pkey` | PRIMARY KEY | `PRIMARY KEY (product_id, warehouse_id)` |

| Index | Définition |
|---|---|
| `stock_snapshot_pkey` | `CREATE UNIQUE INDEX stock_snapshot_pkey ON analytics.stock_snapshot USING btree (product_id, warehouse_id)` |

### `analytics.stock_snapshot_cut` (table)

| Colonne | Type | Null | Défaut / génération | Note |
|---|---|---|---|---|
| `partition_id` | integer | non |  |  |
| `next_offset` | bigint | non |  |  |

| Contrainte | Type | Définition |
|---|---|---|
| `stock_snapshot_cut_next_offset_check` | CHECK | `CHECK ((next_offset >= 0))` |
| `stock_snapshot_cut_pkey` | PRIMARY KEY | `PRIMARY KEY (partition_id)` |

| Index | Définition |
|---|---|
| `stock_snapshot_cut_pkey` | `CREATE UNIQUE INDEX stock_snapshot_cut_pkey ON analytics.stock_snapshot_cut USING btree (partition_id)` |

### `analytics.stock_snapshot_manifests` (table)

| Colonne | Type | Null | Défaut / génération | Note |
|---|---|---|---|---|
| `snapshot_id` | text | non |  |  |
| `manifest` | jsonb | non |  |  |
| `created_at` | timestamp with time zone | non | now() |  |

| Contrainte | Type | Définition |
|---|---|---|
| `stock_snapshot_manifests_pkey` | PRIMARY KEY | `PRIMARY KEY (snapshot_id)` |

| Index | Définition |
|---|---|
| `stock_snapshot_manifests_pkey` | `CREATE UNIQUE INDEX stock_snapshot_manifests_pkey ON analytics.stock_snapshot_manifests USING btree (snapshot_id)` |

### `analytics.stock_snapshot_meta` (table)

| Colonne | Type | Null | Défaut / génération | Note |
|---|---|---|---|---|
| `id` | smallint | non |  |  |
| `snapshot_id` | text | non |  |  |
| `topic` | text | non |  |  |
| `computed_at` | timestamp with time zone | non | now() |  |
| `curated_version` | bigint | non |  |  |
| `keys_count` | integer | non |  |  |
| `events_in_baseline` | bigint | non |  |  |

| Contrainte | Type | Définition |
|---|---|---|
| `stock_snapshot_meta_id_check` | CHECK | `CHECK ((id = 1))` |
| `stock_snapshot_meta_pkey` | PRIMARY KEY | `PRIMARY KEY (id)` |

| Index | Définition |
|---|---|
| `stock_snapshot_meta_pkey` | `CREATE UNIQUE INDEX stock_snapshot_meta_pkey ON analytics.stock_snapshot_meta USING btree (id)` |

### `analytics.warehouse_status` (table)

| Colonne | Type | Null | Défaut / génération | Note |
|---|---|---|---|---|
| `warehouse_id` | bigint | non |  |  |
| `capacity_units` | bigint | non |  |  |
| `used_units` | bigint | non |  |  |
| `saturated` | boolean | oui | généré : ((used_units * 100) > (capacity_units * 90)) |  |
| `event_at` | timestamp with time zone | non |  |  |
| `updated_at` | timestamp with time zone | non | now() |  |

| Contrainte | Type | Définition |
|---|---|---|
| `warehouse_status_capacity_units_check` | CHECK | `CHECK ((capacity_units > 0))` |
| `warehouse_status_used_units_check` | CHECK | `CHECK ((used_units >= 0))` |
| `warehouse_status_pkey` | PRIMARY KEY | `PRIMARY KEY (warehouse_id)` |

| Index | Définition |
|---|---|
| `warehouse_status_pkey` | `CREATE UNIQUE INDEX warehouse_status_pkey ON analytics.warehouse_status USING btree (warehouse_id)` |

### `analytics.weekly_report_files` (table)

| Colonne | Type | Null | Défaut / génération | Note |
|---|---|---|---|---|
| `report_id` | bigint | non |  |  |
| `format` | text | non |  |  |
| `filename` | text | non |  |  |
| `content_type` | text | non |  |  |
| `content` | bytea | non |  |  |
| `sha256` | text | non |  |  |
| `size_bytes` | integer | non |  |  |
| `created_at` | timestamp with time zone | non | now() |  |

| Contrainte | Type | Définition |
|---|---|---|
| `weekly_report_files_format_check` | CHECK | `CHECK ((format = ANY (ARRAY['pdf'::text, 'csv'::text, 'xlsx'::text])))` |
| `weekly_report_files_size_bytes_check` | CHECK | `CHECK ((size_bytes > 0))` |
| `weekly_report_files_report_id_fkey` | FOREIGN KEY (interne) | `FOREIGN KEY (report_id) REFERENCES analytics.weekly_revenue_reports(id) ON DELETE CASCADE` |
| `weekly_report_files_pkey` | PRIMARY KEY | `PRIMARY KEY (report_id, format)` |

| Index | Définition |
|---|---|
| `weekly_report_files_pkey` | `CREATE UNIQUE INDEX weekly_report_files_pkey ON analytics.weekly_report_files USING btree (report_id, format)` |

### `analytics.weekly_report_notifications` (table)

| Colonne | Type | Null | Défaut / génération | Note |
|---|---|---|---|---|
| `id` | bigint | non | identity |  |
| `report_id` | bigint | non |  |  |
| `recipient` | text | non |  |  |
| `kind` | text | non |  |  |
| `status` | text | non |  |  |
| `detail` | text | oui |  |  |
| `sent_at` | timestamp with time zone | oui |  |  |
| `message_id` | text | oui |  |  |
| `attempts` | integer | non | 0 |  |
| `lease_until` | timestamp with time zone | oui |  |  |

| Contrainte | Type | Définition |
|---|---|---|
| `weekly_report_notifications_kind_check` | CHECK | `CHECK ((kind = ANY (ARRAY['NEW'::text, 'REVISION'::text])))` |
| `weekly_report_notifications_status_check` | CHECK | `CHECK ((status = ANY (ARRAY['SENDING'::text, 'SENT'::text, 'UNCERTAIN'::text, 'FAILED'::text, 'NOT_CONFIGURED'::text, 'SKIPPED'::text])))` |
| `weekly_report_notifications_report_id_fkey` | FOREIGN KEY (interne) | `FOREIGN KEY (report_id) REFERENCES analytics.weekly_revenue_reports(id) ON DELETE CASCADE` |
| `weekly_report_notifications_pkey` | PRIMARY KEY | `PRIMARY KEY (id)` |
| `weekly_report_notifications_report_id_recipient_key` | UNIQUE | `UNIQUE (report_id, recipient)` |

| Index | Définition |
|---|---|
| `weekly_report_notifications_pkey` | `CREATE UNIQUE INDEX weekly_report_notifications_pkey ON analytics.weekly_report_notifications USING btree (id)` |
| `weekly_report_notifications_report_id_recipient_key` | `CREATE UNIQUE INDEX weekly_report_notifications_report_id_recipient_key ON analytics.weekly_report_notifications USING btree (report_id, recipient)` |

### `analytics.weekly_report_publications` (table)

Une ligne par rapport (révision) et par cible Delta : PENDING tant que la table de consommation ne contient pas la ligne, DONE ensuite. Clés stables : rapport/révision et jour.

| Colonne | Type | Null | Défaut / génération | Note |
|---|---|---|---|---|
| `report_id` | bigint | non |  |  |
| `target` | text | non |  |  |
| `status` | text | non | 'PENDING'::text |  |
| `attempts` | integer | non | 0 |  |
| `detail` | text | oui |  |  |
| `updated_at` | timestamp with time zone | non | now() |  |

| Contrainte | Type | Définition |
|---|---|---|
| `weekly_report_publications_status_check` | CHECK | `CHECK ((status = ANY (ARRAY['PENDING'::text, 'DONE'::text, 'FAILED'::text])))` |
| `weekly_report_publications_target_check` | CHECK | `CHECK ((target = ANY (ARRAY['DELTA_WEEKLY'::text, 'DELTA_DAILY'::text])))` |
| `weekly_report_publications_report_id_fkey` | FOREIGN KEY (interne) | `FOREIGN KEY (report_id) REFERENCES analytics.weekly_revenue_reports(id) ON DELETE CASCADE` |
| `weekly_report_publications_pkey` | PRIMARY KEY | `PRIMARY KEY (report_id, target)` |

| Index | Définition |
|---|---|
| `weekly_report_publications_pkey` | `CREATE UNIQUE INDEX weekly_report_publications_pkey ON analytics.weekly_report_publications USING btree (report_id, target)` |

### `analytics.weekly_report_requests` (table)

| Colonne | Type | Null | Défaut / génération | Note |
|---|---|---|---|---|
| `id` | bigint | non | identity |  |
| `week_start` | date | non |  |  |
| `requested_by` | text | non |  |  |
| `requested_at` | timestamp with time zone | non | now() |  |
| `status` | text | non | 'PENDING'::text |  |
| `dag_run_id` | text | oui |  |  |
| `report_id` | bigint | oui |  |  |
| `outcome` | text | oui |  |  |
| `updated_at` | timestamp with time zone | non | now() |  |
| `lease_until` | timestamp with time zone | oui |  |  |

| Contrainte | Type | Définition |
|---|---|---|
| `weekly_report_requests_status_check` | CHECK | `CHECK ((status = ANY (ARRAY['PENDING'::text, 'RUNNING'::text, 'DONE'::text, 'FAILED'::text])))` |
| `weekly_report_requests_report_id_fkey` | FOREIGN KEY (interne) | `FOREIGN KEY (report_id) REFERENCES analytics.weekly_revenue_reports(id)` |
| `weekly_report_requests_pkey` | PRIMARY KEY | `PRIMARY KEY (id)` |

| Index | Définition |
|---|---|
| `weekly_report_requests_in_flight` | `CREATE UNIQUE INDEX weekly_report_requests_in_flight ON analytics.weekly_report_requests USING btree (week_start) WHERE (status = ANY (ARRAY['PENDING'::text, 'RUNNING'::text]))` |
| `weekly_report_requests_pkey` | `CREATE UNIQUE INDEX weekly_report_requests_pkey ON analytics.weekly_report_requests USING btree (id)` |

### `analytics.weekly_revenue_reports` (table)

| Colonne | Type | Null | Défaut / génération | Note |
|---|---|---|---|---|
| `id` | bigint | non | identity |  |
| `week_start` | date | non |  |  |
| `week_label` | text | non |  |  |
| `tz` | text | non | 'Europe/Paris'::text |  |
| `period_start` | timestamp with time zone | non |  |  |
| `period_end` | timestamp with time zone | non |  |  |
| `revision` | integer | non |  |  |
| `status` | text | non |  |  |
| `currency` | text | non |  |  |
| `gross_paid_cents` | bigint | non |  |  |
| `refunds_cents` | bigint | non |  |  |
| `net_cash_cents` | bigint | non |  |  |
| `sales_cents` | bigint | non |  |  |
| `paid_orders` | integer | non |  |  |
| `created_orders` | integer | non |  |  |
| `avg_basket_cents` | bigint | oui |  |  |
| `declined_attempts` | integer | non |  |  |
| `detail` | jsonb | non |  |  |
| `fingerprint` | text | non |  |  |
| `calc_version` | text | non |  |  |
| `curated_version` | bigint | non |  |  |
| `data_fresh_until` | timestamp with time zone | oui |  |  |
| `run_id` | text | non |  |  |
| `trigger_kind` | text | non |  |  |
| `requested_by` | text | oui |  |  |
| `supersedes_id` | bigint | oui |  |  |
| `change_summary` | jsonb | oui |  |  |
| `computed_at` | timestamp with time zone | non | now() |  |
| `last_checked_at` | timestamp with time zone | non | now() |  |
| `last_run_id` | text | non |  |  |

| Contrainte | Type | Définition |
|---|---|---|
| `weekly_revenue_reports_check` | CHECK | `CHECK ((net_cash_cents = (gross_paid_cents - refunds_cents)))` |
| `weekly_revenue_reports_created_orders_check` | CHECK | `CHECK ((created_orders >= 0))` |
| `weekly_revenue_reports_declined_attempts_check` | CHECK | `CHECK ((declined_attempts >= 0))` |
| `weekly_revenue_reports_gross_paid_cents_check` | CHECK | `CHECK ((gross_paid_cents >= 0))` |
| `weekly_revenue_reports_paid_orders_check` | CHECK | `CHECK ((paid_orders >= 0))` |
| `weekly_revenue_reports_refunds_cents_check` | CHECK | `CHECK ((refunds_cents >= 0))` |
| `weekly_revenue_reports_revision_check` | CHECK | `CHECK ((revision >= 1))` |
| `weekly_revenue_reports_sales_cents_check` | CHECK | `CHECK ((sales_cents >= 0))` |
| `weekly_revenue_reports_status_check` | CHECK | `CHECK ((status = ANY (ARRAY['CURRENT'::text, 'SUPERSEDED'::text])))` |
| `weekly_revenue_reports_trigger_kind_check` | CHECK | `CHECK ((trigger_kind = ANY (ARRAY['SCHEDULED'::text, 'MANUAL'::text])))` |
| `weekly_revenue_reports_supersedes_id_fkey` | FOREIGN KEY (interne) | `FOREIGN KEY (supersedes_id) REFERENCES analytics.weekly_revenue_reports(id)` |
| `weekly_revenue_reports_pkey` | PRIMARY KEY | `PRIMARY KEY (id)` |
| `weekly_revenue_reports_week_start_revision_key` | UNIQUE | `UNIQUE (week_start, revision)` |

| Index | Définition |
|---|---|
| `weekly_revenue_one_current` | `CREATE UNIQUE INDEX weekly_revenue_one_current ON analytics.weekly_revenue_reports USING btree (week_start) WHERE (status = 'CURRENT'::text)` |
| `weekly_revenue_recent` | `CREATE INDEX weekly_revenue_recent ON analytics.weekly_revenue_reports USING btree (week_start DESC, revision DESC)` |
| `weekly_revenue_reports_pkey` | `CREATE UNIQUE INDEX weekly_revenue_reports_pkey ON analytics.weekly_revenue_reports USING btree (id)` |
| `weekly_revenue_reports_week_start_revision_key` | `CREATE UNIQUE INDEX weekly_revenue_reports_week_start_revision_key ON analytics.weekly_revenue_reports USING btree (week_start, revision)` |

### Triggers

| Table | Trigger | Définition |
|---|---|---|
| `alerts` | `alerts_lifecycle_trg` | `CREATE TRIGGER alerts_lifecycle_trg AFTER INSERT OR UPDATE OF active, severity, message ON analytics.alerts FOR EACH ROW EXECUTE FUNCTION analytics.alerts_lifecycle()` |

## Schéma PostgreSQL `repairs` — repairs-service

Rôles : `repairs_owner / repairs_svc` (propriétaire pour les migrations / exécution limitée).

### `repairs.idempotency_keys` (table)

| Colonne | Type | Null | Défaut / génération | Note |
|---|---|---|---|---|
| `scope` | text | non |  |  |
| `actor` | text | non |  |  |
| `idem_key` | text | non |  |  |
| `request_hash` | character(64) | non |  |  |
| `response_status` | integer | non |  |  |
| `response_body` | jsonb | non |  |  |
| `created_at` | timestamp with time zone | non | now() |  |
| `expires_at` | timestamp with time zone | non |  |  |

| Contrainte | Type | Définition |
|---|---|---|
| `idempotency_keys_pkey` | PRIMARY KEY | `PRIMARY KEY (scope, actor, idem_key)` |

| Index | Définition |
|---|---|
| `idempotency_expires_idx` | `CREATE INDEX idempotency_expires_idx ON repairs.idempotency_keys USING btree (expires_at)` |
| `idempotency_keys_pkey` | `CREATE UNIQUE INDEX idempotency_keys_pkey ON repairs.idempotency_keys USING btree (scope, actor, idem_key)` |

### `repairs.outbox_events` (table)

| Colonne | Type | Null | Défaut / génération | Note |
|---|---|---|---|---|
| `event_id` | uuid | non |  |  |
| `event_type` | text | non |  |  |
| `schema_version` | integer | non |  |  |
| `aggregate_type` | text | non |  |  |
| `aggregate_id` | text | non |  |  |
| `correlation_id` | text | non |  |  |
| `occurred_at` | timestamp with time zone | non |  |  |
| `payload` | jsonb | non |  |  |
| `created_at` | timestamp with time zone | non | now() |  |
| `published_at` | timestamp with time zone | oui |  |  |
| `publish_attempts` | integer | non | 0 |  |

| Contrainte | Type | Définition |
|---|---|---|
| `outbox_events_schema_version_check` | CHECK | `CHECK ((schema_version >= 1))` |
| `outbox_events_pkey` | PRIMARY KEY | `PRIMARY KEY (event_id)` |

| Index | Définition |
|---|---|
| `outbox_events_pkey` | `CREATE UNIQUE INDEX outbox_events_pkey ON repairs.outbox_events USING btree (event_id)` |
| `outbox_unpublished_idx` | `CREATE INDEX outbox_unpublished_idx ON repairs.outbox_events USING btree (occurred_at, event_id) WHERE (published_at IS NULL)` |

### `repairs.repair_assignments` (table)

| Colonne | Type | Null | Défaut / génération | Note |
|---|---|---|---|---|
| `id` | uuid | non |  |  |
| `request_id` | uuid | non |  |  |
| `repairer_id` | uuid | non |  |  |
| `status` | text | non |  |  |
| `note` | text | oui |  |  |
| `created_by` | text | non |  |  |
| `repairer_notified` | boolean | non | false |  |
| `created_at` | timestamp with time zone | non | now() |  |
| `updated_at` | timestamp with time zone | non | now() |  |

| Contrainte | Type | Définition |
|---|---|---|
| `assignment_completed_ts` | CHECK | `CHECK (((status <> 'COMPLETED'::text) OR (updated_at IS NOT NULL)))` |
| `repair_assignments_created_by_check` | CHECK | `CHECK ((length(btrim(created_by)) > 0))` |
| `repair_assignments_note_check` | CHECK | `CHECK (((note IS NULL) OR (length(note) <= 500)))` |
| `repair_assignments_status_check` | CHECK | `CHECK ((status = ANY (ARRAY['CONTACTED'::text, 'ACCEPTED'::text, 'IN_PROGRESS'::text, 'COMPLETED'::text, 'DECLINED'::text, 'CANCELLED'::text])))` |
| `repair_assignments_repairer_id_fkey` | FOREIGN KEY (interne) | `FOREIGN KEY (repairer_id) REFERENCES repairs.repairers(id)` |
| `repair_assignments_request_id_fkey` | FOREIGN KEY (interne) | `FOREIGN KEY (request_id) REFERENCES repairs.repair_requests(id)` |
| `repair_assignments_pkey` | PRIMARY KEY | `PRIMARY KEY (id)` |

| Index | Définition |
|---|---|
| `repair_assignments_one_active_idx` | `CREATE UNIQUE INDEX repair_assignments_one_active_idx ON repairs.repair_assignments USING btree (request_id) WHERE (status = ANY (ARRAY['CONTACTED'::text, 'ACCEPTED'::text, 'IN_PROGRESS'::text]))` |
| `repair_assignments_pkey` | `CREATE UNIQUE INDEX repair_assignments_pkey ON repairs.repair_assignments USING btree (id)` |
| `repair_assignments_repairer_idx` | `CREATE INDEX repair_assignments_repairer_idx ON repairs.repair_assignments USING btree (repairer_id, status)` |
| `repair_assignments_request_idx` | `CREATE INDEX repair_assignments_request_idx ON repairs.repair_assignments USING btree (request_id, created_at)` |

### `repairs.repair_events` (table)

| Colonne | Type | Null | Défaut / génération | Note |
|---|---|---|---|---|
| `id` | bigint | non | identity |  |
| `request_id` | uuid | non |  |  |
| `event_type` | text | non |  |  |
| `from_status` | text | oui |  |  |
| `to_status` | text | non |  |  |
| `actor` | text | non |  |  |
| `detail` | jsonb | non | '{}'::jsonb |  |
| `occurred_at` | timestamp with time zone | non | now() |  |

| Contrainte | Type | Définition |
|---|---|---|
| `repair_events_request_id_fkey` | FOREIGN KEY (interne) | `FOREIGN KEY (request_id) REFERENCES repairs.repair_requests(id)` |
| `repair_events_pkey` | PRIMARY KEY | `PRIMARY KEY (id)` |

| Index | Définition |
|---|---|
| `repair_events_pkey` | `CREATE UNIQUE INDEX repair_events_pkey ON repairs.repair_events USING btree (id)` |
| `repair_events_request_idx` | `CREATE INDEX repair_events_request_idx ON repairs.repair_events USING btree (request_id, occurred_at, id)` |

### `repairs.repair_proposals` (table)

| Colonne | Type | Null | Défaut / génération | Note |
|---|---|---|---|---|
| `id` | uuid | non |  |  |
| `request_id` | uuid | non |  |  |
| `rank` | integer | non |  |  |
| `product_id` | integer | non |  |  |
| `product_sku` | text | non |  |  |
| `product_name` | text | non |  |  |
| `unit_id` | uuid | non |  |  |
| `unit_serial` | text | non |  |  |
| `warehouse_id` | bigint | non |  |  |
| `grade` | text | non |  |  |
| `price_cents` | integer | non |  |  |
| `match_type` | text | non |  |  |
| `score` | integer | non |  |  |
| `explanation` | jsonb | non |  |  |
| `status` | text | non | 'PROPOSED'::text |  |
| `reservation_id` | uuid | oui |  |  |
| `created_at` | timestamp with time zone | non | now() |  |
| `decided_at` | timestamp with time zone | oui |  |  |
| `need_category` | text | oui |  |  |
| `unit_ids` | uuid[] | oui |  |  |

| Contrainte | Type | Définition |
|---|---|---|
| `proposal_accepted_has_reservation` | CHECK | `CHECK (((status <> 'ACCEPTED'::text) OR (reservation_id IS NOT NULL)))` |
| `proposal_status_valid` | CHECK | `CHECK ((status = ANY (ARRAY['PROPOSED'::text, 'ACCEPTED'::text, 'REJECTED'::text, 'UNAVAILABLE'::text, 'SUPERSEDED'::text])))` |
| `repair_proposals_grade_check` | CHECK | `CHECK ((grade = ANY (ARRAY['A'::text, 'B'::text, 'C'::text])))` |
| `repair_proposals_match_type_check` | CHECK | `CHECK ((match_type = ANY (ARRAY['EXACT'::text, 'DOCUMENTED'::text])))` |
| `repair_proposals_need_category_check` | CHECK | `CHECK (((need_category IS NULL) OR (need_category = ANY (ARRAY['PUMP'::text, 'ELECTRONIC_BOARD'::text, 'MOTOR'::text, 'SENSOR'::text, 'ACCESSORY'::text]))))` |
| `repair_proposals_price_cents_check` | CHECK | `CHECK ((price_cents >= 0))` |
| `repair_proposals_rank_check` | CHECK | `CHECK ((rank >= 1))` |
| `repair_proposals_score_check` | CHECK | `CHECK (((score >= 0) AND (score <= 100)))` |
| `repair_proposals_request_id_fkey` | FOREIGN KEY (interne) | `FOREIGN KEY (request_id) REFERENCES repairs.repair_requests(id)` |
| `repair_proposals_pkey` | PRIMARY KEY | `PRIMARY KEY (id)` |

| Index | Définition |
|---|---|
| `repair_proposals_one_accepted_per_need_idx` | `CREATE UNIQUE INDEX repair_proposals_one_accepted_per_need_idx ON repairs.repair_proposals USING btree (request_id, COALESCE(need_category, '*'::text)) WHERE (status = 'ACCEPTED'::text)` |
| `repair_proposals_pkey` | `CREATE UNIQUE INDEX repair_proposals_pkey ON repairs.repair_proposals USING btree (id)` |
| `repair_proposals_request_idx` | `CREATE INDEX repair_proposals_request_idx ON repairs.repair_proposals USING btree (request_id, rank)` |

### `repairs.repair_requests` (table)

| Colonne | Type | Null | Défaut / génération | Note |
|---|---|---|---|---|
| `id` | uuid | non |  |  |
| `created_by` | text | non |  |  |
| `requester_label` | text | non |  |  |
| `equipment_model` | text | non |  |  |
| `equipment_serial` | text | oui |  |  |
| `category` | text | oui |  |  |
| `symptom` | text | non |  |  |
| `budget_cents` | integer | oui |  |  |
| `status` | text | non | 'SUBMITTED'::text |  |
| `match_report` | jsonb | oui |  |  |
| `match_error` | text | oui |  |  |
| `matched_at` | timestamp with time zone | oui |  |  |
| `completed_at` | timestamp with time zone | oui |  |  |
| `cancelled_at` | timestamp with time zone | oui |  |  |
| `version` | bigint | non | 0 |  |
| `created_at` | timestamp with time zone | non | now() |  |
| `updated_at` | timestamp with time zone | non | now() |  |
| `additional_categories` | text[] | non | '{}'::text[] |  |
| `quantity` | integer | non | 1 |  |
| `urgency` | text | non | 'NORMAL'::text |  |
| `due_date` | date | oui |  |  |
| `documents` | jsonb | non | '[]'::jsonb |  |
| `sector` | text | oui |  |  |

| Contrainte | Type | Définition |
|---|---|---|
| `repair_additional_categories_valid` | CHECK | `CHECK (((additional_categories <@ ARRAY['PUMP'::text, 'ELECTRONIC_BOARD'::text, 'MOTOR'::text, 'SENSOR'::text, 'ACCESSORY'::text]) AND (cardinality(additional_categories) <= 3) AND ((cardinality(additional_categories) = 0) OR (category IS NOT NULL)) AND ((category IS NULL) OR (NOT (category = ANY (additional_categories))))))` |
| `repair_cancelled_ts` | CHECK | `CHECK (((status <> 'CANCELLED'::text) OR (cancelled_at IS NOT NULL)))` |
| `repair_completed_ts` | CHECK | `CHECK (((status <> 'COMPLETED'::text) OR (completed_at IS NOT NULL)))` |
| `repair_requests_budget_cents_check` | CHECK | `CHECK (((budget_cents IS NULL) OR (budget_cents > 0)))` |
| `repair_requests_category_check` | CHECK | `CHECK (((category IS NULL) OR (category = ANY (ARRAY['PUMP'::text, 'ELECTRONIC_BOARD'::text, 'MOTOR'::text, 'SENSOR'::text, 'ACCESSORY'::text]))))` |
| `repair_requests_created_by_check` | CHECK | `CHECK ((length(btrim(created_by)) > 0))` |
| `repair_requests_documents_check` | CHECK | `CHECK (((jsonb_typeof(documents) = 'array'::text) AND (jsonb_array_length(documents) <= 5)))` |
| `repair_requests_equipment_model_check` | CHECK | `CHECK (((length(btrim(equipment_model)) >= 1) AND (length(btrim(equipment_model)) <= 120)))` |
| `repair_requests_equipment_serial_check` | CHECK | `CHECK (((equipment_serial IS NULL) OR (length(equipment_serial) <= 80)))` |
| `repair_requests_quantity_check` | CHECK | `CHECK (((quantity >= 1) AND (quantity <= 20)))` |
| `repair_requests_sector_check` | CHECK | `CHECK (((sector IS NULL) OR (sector ~ '^[A-Z][A-Z0-9_]{1,39}$'::text)))` |
| `repair_requests_symptom_check` | CHECK | `CHECK (((length(btrim(symptom)) >= 1) AND (length(btrim(symptom)) <= 2000)))` |
| `repair_requests_urgency_check` | CHECK | `CHECK ((urgency = ANY (ARRAY['LOW'::text, 'NORMAL'::text, 'HIGH'::text, 'CRITICAL'::text])))` |
| `repair_status_valid` | CHECK | `CHECK ((status = ANY (ARRAY['SUBMITTED'::text, 'MATCHED'::text, 'NO_MATCH'::text, 'ACCEPTED'::text, 'COMPLETED'::text, 'CANCELLED'::text])))` |
| `repair_requests_pkey` | PRIMARY KEY | `PRIMARY KEY (id)` |

| Index | Définition |
|---|---|
| `repair_requests_owner_idx` | `CREATE INDEX repair_requests_owner_idx ON repairs.repair_requests USING btree (created_by, created_at DESC)` |
| `repair_requests_pkey` | `CREATE UNIQUE INDEX repair_requests_pkey ON repairs.repair_requests USING btree (id)` |
| `repair_requests_priority_idx` | `CREATE INDEX repair_requests_priority_idx ON repairs.repair_requests USING btree (urgency, due_date, created_at)` |
| `repair_requests_status_idx` | `CREATE INDEX repair_requests_status_idx ON repairs.repair_requests USING btree (status, created_at DESC)` |

### `repairs.repairers` (table)

| Colonne | Type | Null | Défaut / génération | Note |
|---|---|---|---|---|
| `id` | uuid | non |  |  |
| `name` | text | non |  |  |
| `contact_name` | text | oui |  |  |
| `email` | text | oui |  |  |
| `phone` | text | oui |  |  |
| `city` | text | oui |  |  |
| `country` | text | non | 'FR'::text |  |
| `sectors` | text[] | non |  |  |
| `categories` | text[] | non | '{}'::text[] |  |
| `specialties` | text | oui |  |  |
| `certifications` | text | oui |  |  |
| `availability` | text | non | 'AVAILABLE'::text |  |
| `max_open_jobs` | integer | non | 5 |  |
| `active` | boolean | non | true |  |
| `synthetic` | boolean | non | false |  |
| `version` | bigint | non | 0 |  |
| `created_at` | timestamp with time zone | non | now() |  |
| `updated_at` | timestamp with time zone | non | now() |  |

| Contrainte | Type | Définition |
|---|---|---|
| `repairers_availability_check` | CHECK | `CHECK ((availability = ANY (ARRAY['AVAILABLE'::text, 'LIMITED'::text, 'UNAVAILABLE'::text])))` |
| `repairers_categories_check` | CHECK | `CHECK ((categories <@ ARRAY['PUMP'::text, 'ELECTRONIC_BOARD'::text, 'MOTOR'::text, 'SENSOR'::text, 'ACCESSORY'::text]))` |
| `repairers_certifications_check` | CHECK | `CHECK (((certifications IS NULL) OR (length(certifications) <= 300)))` |
| `repairers_city_check` | CHECK | `CHECK (((city IS NULL) OR (length(city) <= 80)))` |
| `repairers_contact_name_check` | CHECK | `CHECK (((contact_name IS NULL) OR (length(contact_name) <= 120)))` |
| `repairers_country_check` | CHECK | `CHECK ((country ~ '^[A-Z]{2}$'::text))` |
| `repairers_email_check` | CHECK | `CHECK (((email IS NULL) OR ((length(email) <= 200) AND (email ~ '^[^@[:space:]]+@[^@[:space:]]+\.[^@[:space:]]+$'::text))))` |
| `repairers_max_open_jobs_check` | CHECK | `CHECK (((max_open_jobs >= 1) AND (max_open_jobs <= 100)))` |
| `repairers_name_check` | CHECK | `CHECK (((length(btrim(name)) >= 2) AND (length(btrim(name)) <= 120)))` |
| `repairers_phone_check` | CHECK | `CHECK (((phone IS NULL) OR (length(phone) <= 40)))` |
| `repairers_sectors_check` | CHECK | `CHECK (((cardinality(sectors) >= 1) AND (cardinality(sectors) <= 8)))` |
| `repairers_specialties_check` | CHECK | `CHECK (((specialties IS NULL) OR (length(specialties) <= 400)))` |
| `repairers_pkey` | PRIMARY KEY | `PRIMARY KEY (id)` |

| Index | Définition |
|---|---|
| `repairers_name_idx` | `CREATE UNIQUE INDEX repairers_name_idx ON repairs.repairers USING btree (lower(name))` |
| `repairers_pkey` | `CREATE UNIQUE INDEX repairers_pkey ON repairs.repairers USING btree (id)` |
| `repairers_search_idx` | `CREATE INDEX repairers_search_idx ON repairs.repairers USING btree (active, availability)` |

### Triggers

| Table | Trigger | Définition |
|---|---|---|
| `repair_requests` | `repair_requests_touch` | `CREATE TRIGGER repair_requests_touch BEFORE UPDATE ON repairs.repair_requests FOR EACH ROW EXECUTE FUNCTION repairs.touch_updated_at()` |

## Schéma PostgreSQL `assistant` — assistant-service

Rôles : `assistant_owner / assistant_svc` (propriétaire pour les migrations / exécution limitée).

### `assistant.automation_runs` (table)

| Colonne | Type | Null | Défaut / génération | Note |
|---|---|---|---|---|
| `id` | uuid | non | gen_random_uuid() |  |
| `automation` | text | non |  |  |
| `window_key` | text | non |  |  |
| `state` | text | non | 'running'::text |  |
| `detail` | jsonb | oui |  |  |
| `started_at` | timestamp with time zone | non | now() |  |
| `finished_at` | timestamp with time zone | oui |  |  |

| Contrainte | Type | Définition |
|---|---|---|
| `automation_runs_automation_check` | CHECK | `CHECK ((automation = ANY (ARRAY['daily_report'::text, 'weekly_report'::text, 'low_stock_replenishment'::text])))` |
| `automation_runs_state_check` | CHECK | `CHECK ((state = ANY (ARRAY['running'::text, 'done'::text, 'partial'::text, 'failed'::text, 'skipped'::text])))` |
| `automation_runs_pkey` | PRIMARY KEY | `PRIMARY KEY (id)` |
| `automation_runs_automation_window_key_key` | UNIQUE | `UNIQUE (automation, window_key)` |

| Index | Définition |
|---|---|
| `automation_runs_automation_window_key_key` | `CREATE UNIQUE INDEX automation_runs_automation_window_key_key ON assistant.automation_runs USING btree (automation, window_key)` |
| `automation_runs_pkey` | `CREATE UNIQUE INDEX automation_runs_pkey ON assistant.automation_runs USING btree (id)` |

### `assistant.chat_submissions` (table)

| Colonne | Type | Null | Défaut / génération | Note |
|---|---|---|---|---|
| `owner_sub` | text | non |  |  |
| `audience` | text | non |  |  |
| `idem_key` | text | non |  |  |
| `request_hash` | character(64) | non |  |  |
| `task_id` | uuid | oui |  |  |
| `conversation_id` | uuid | oui |  |  |
| `created_at` | timestamp with time zone | non | now() |  |
| `expires_at` | timestamp with time zone | non | (now() + '24:00:00'::interval) |  |

| Contrainte | Type | Définition |
|---|---|---|
| `chat_submissions_audience_check` | CHECK | `CHECK ((audience = ANY (ARRAY['staff'::text, 'customer'::text])))` |
| `chat_submissions_task_id_fkey` | FOREIGN KEY (interne) | `FOREIGN KEY (task_id) REFERENCES assistant.tasks(id) ON DELETE CASCADE` |
| `chat_submissions_pkey` | PRIMARY KEY | `PRIMARY KEY (owner_sub, audience, idem_key)` |

| Index | Définition |
|---|---|
| `chat_submissions_expires_idx` | `CREATE INDEX chat_submissions_expires_idx ON assistant.chat_submissions USING btree (expires_at)` |
| `chat_submissions_pkey` | `CREATE UNIQUE INDEX chat_submissions_pkey ON assistant.chat_submissions USING btree (owner_sub, audience, idem_key)` |

### `assistant.conversations` (table)

| Colonne | Type | Null | Défaut / génération | Note |
|---|---|---|---|---|
| `id` | uuid | non | gen_random_uuid() |  |
| `owner_sub` | text | non |  |  |
| `title` | text | oui |  |  |
| `created_at` | timestamp with time zone | non | now() |  |
| `updated_at` | timestamp with time zone | non | now() |  |
| `audience` | text | non | 'staff'::text |  |

| Contrainte | Type | Définition |
|---|---|---|
| `conversations_audience_check` | CHECK | `CHECK ((audience = ANY (ARRAY['staff'::text, 'customer'::text])))` |
| `conversations_owner_sub_check` | CHECK | `CHECK ((length(btrim(owner_sub)) > 0))` |
| `conversations_title_check` | CHECK | `CHECK (((title IS NULL) OR (length(title) <= 200)))` |
| `conversations_pkey` | PRIMARY KEY | `PRIMARY KEY (id)` |

| Index | Définition |
|---|---|
| `conversations_audience_idx` | `CREATE INDEX conversations_audience_idx ON assistant.conversations USING btree (owner_sub, audience, updated_at DESC)` |
| `conversations_owner_idx` | `CREATE INDEX conversations_owner_idx ON assistant.conversations USING btree (owner_sub, updated_at DESC)` |
| `conversations_pkey` | `CREATE UNIQUE INDEX conversations_pkey ON assistant.conversations USING btree (id)` |

### `assistant.messages` (table)

| Colonne | Type | Null | Défaut / génération | Note |
|---|---|---|---|---|
| `id` | bigint | non | identity (always) |  |
| `conversation_id` | uuid | non |  |  |
| `role` | text | non |  |  |
| `content` | text | non |  |  |
| `provider` | text | oui |  |  |
| `model` | text | oui |  |  |
| `task_id` | uuid | oui |  |  |
| `created_at` | timestamp with time zone | non | now() |  |

| Contrainte | Type | Définition |
|---|---|---|
| `messages_content_check` | CHECK | `CHECK ((length(content) <= 20000))` |
| `messages_role_check` | CHECK | `CHECK ((role = ANY (ARRAY['user'::text, 'assistant'::text])))` |
| `messages_conversation_id_fkey` | FOREIGN KEY (interne) | `FOREIGN KEY (conversation_id) REFERENCES assistant.conversations(id) ON DELETE CASCADE` |
| `messages_pkey` | PRIMARY KEY | `PRIMARY KEY (id)` |

| Index | Définition |
|---|---|
| `messages_conversation_idx` | `CREATE INDEX messages_conversation_idx ON assistant.messages USING btree (conversation_id, id)` |
| `messages_pkey` | `CREATE UNIQUE INDEX messages_pkey ON assistant.messages USING btree (id)` |

### `assistant.proposal_events` (table)

| Colonne | Type | Null | Défaut / génération | Note |
|---|---|---|---|---|
| `id` | bigint | non | identity (always) |  |
| `proposal_id` | uuid | non |  |  |
| `event_type` | text | non |  |  |
| `from_status` | text | oui |  |  |
| `to_status` | text | oui |  |  |
| `actor` | text | non |  |  |
| `detail` | jsonb | non | '{}'::jsonb |  |
| `occurred_at` | timestamp with time zone | non | now() |  |

| Contrainte | Type | Définition |
|---|---|---|
| `proposal_events_pkey` | PRIMARY KEY | `PRIMARY KEY (id)` |

| Index | Définition |
|---|---|
| `proposal_events_idx` | `CREATE INDEX proposal_events_idx ON assistant.proposal_events USING btree (proposal_id, id)` |
| `proposal_events_pkey` | `CREATE UNIQUE INDEX proposal_events_pkey ON assistant.proposal_events USING btree (id)` |

### `assistant.provider_calls` (table)

| Colonne | Type | Null | Défaut / génération | Note |
|---|---|---|---|---|
| `id` | bigint | non | identity (always) |  |
| `task_id` | uuid | oui |  |  |
| `conversation_id` | uuid | oui |  |  |
| `correlation_id` | text | oui |  |  |
| `purpose` | text | non | 'chat'::text |  |
| `provider` | text | non |  |  |
| `model` | text | oui |  |  |
| `attempt` | integer | non | 1 |  |
| `outcome` | text | non |  |  |
| `reason` | text | oui |  |  |
| `latency_ms` | integer | oui |  |  |
| `tokens_in` | integer | oui |  |  |
| `tokens_out` | integer | oui |  |  |
| `cached_tokens` | integer | oui |  |  |
| `truncated` | boolean | non | false |  |
| `created_at` | timestamp with time zone | non | now() |  |

| Contrainte | Type | Définition |
|---|---|---|
| `provider_calls_pkey` | PRIMARY KEY | `PRIMARY KEY (id)` |

| Index | Définition |
|---|---|
| `provider_calls_pkey` | `CREATE UNIQUE INDEX provider_calls_pkey ON assistant.provider_calls USING btree (id)` |
| `provider_calls_task_idx` | `CREATE INDEX provider_calls_task_idx ON assistant.provider_calls USING btree (task_id, id)` |
| `provider_calls_time_idx` | `CREATE INDEX provider_calls_time_idx ON assistant.provider_calls USING btree (created_at DESC)` |

### `assistant.provider_events` (table)

| Colonne | Type | Null | Défaut / génération | Note |
|---|---|---|---|---|
| `id` | bigint | non | identity (always) |  |
| `conversation_id` | uuid | oui |  |  |
| `task_id` | uuid | oui |  |  |
| `from_provider` | text | oui |  |  |
| `to_provider` | text | non |  |  |
| `cause` | text | non |  |  |
| `occurred_at` | timestamp with time zone | non | now() |  |

| Contrainte | Type | Définition |
|---|---|---|
| `provider_events_pkey` | PRIMARY KEY | `PRIMARY KEY (id)` |

| Index | Définition |
|---|---|
| `provider_events_pkey` | `CREATE UNIQUE INDEX provider_events_pkey ON assistant.provider_events USING btree (id)` |

### `assistant.purchase_proposals` (table)

| Colonne | Type | Null | Défaut / génération | Note |
|---|---|---|---|---|
| `id` | uuid | non | gen_random_uuid() |  |
| `created_by` | text | non |  |  |
| `status` | text | non | 'DRAFT'::text |  |
| `version` | integer | non | 1 |  |
| `budget_cents` | bigint | non |  |  |
| `plan` | jsonb | non |  |  |
| `supplier` | text | non | 'SIMULATED'::text |  |
| `content_hash` | text | non |  |  |
| `expires_at` | timestamp with time zone | non |  |  |
| `approved_by` | text | oui |  |  |
| `approved_at` | timestamp with time zone | oui |  |  |
| `approved_version` | integer | oui |  |  |
| `approved_hash` | text | oui |  |  |
| `decision_note` | text | oui |  |  |
| `creation_key` | text | oui |  |  |
| `execution_key` | text | oui |  |  |
| `executed_at` | timestamp with time zone | oui |  |  |
| `execution_ref` | text | oui |  |  |
| `source_task_id` | uuid | oui |  |  |
| `created_at` | timestamp with time zone | non | now() |  |
| `updated_at` | timestamp with time zone | non | now() |  |

| Contrainte | Type | Définition |
|---|---|---|
| `approved_requires_binding` | CHECK | `CHECK (((status <> ALL (ARRAY['APPROVED'::text, 'EXECUTING'::text, 'COMPLETED'::text])) OR ((approved_hash IS NOT NULL) AND (approved_version IS NOT NULL) AND (approved_by IS NOT NULL))))` |
| `purchase_proposals_budget_cents_check` | CHECK | `CHECK ((budget_cents >= 0))` |
| `purchase_proposals_content_hash_check` | CHECK | `CHECK ((length(content_hash) = 64))` |
| `purchase_proposals_decision_note_check` | CHECK | `CHECK (((decision_note IS NULL) OR (length(decision_note) <= 500)))` |
| `purchase_proposals_status_check` | CHECK | `CHECK ((status = ANY (ARRAY['DRAFT'::text, 'PENDING_APPROVAL'::text, 'APPROVED'::text, 'REJECTED'::text, 'EXECUTING'::text, 'COMPLETED'::text, 'FAILED'::text, 'EXPIRED'::text])))` |
| `purchase_proposals_supplier_check` | CHECK | `CHECK ((supplier = 'SIMULATED'::text))` |
| `purchase_proposals_version_check` | CHECK | `CHECK ((version >= 1))` |
| `purchase_proposals_pkey` | PRIMARY KEY | `PRIMARY KEY (id)` |
| `purchase_proposals_creation_key_key` | UNIQUE | `UNIQUE (creation_key)` |
| `purchase_proposals_execution_key_key` | UNIQUE | `UNIQUE (execution_key)` |

| Index | Définition |
|---|---|
| `purchase_proposals_creation_key_key` | `CREATE UNIQUE INDEX purchase_proposals_creation_key_key ON assistant.purchase_proposals USING btree (creation_key)` |
| `purchase_proposals_execution_key_key` | `CREATE UNIQUE INDEX purchase_proposals_execution_key_key ON assistant.purchase_proposals USING btree (execution_key)` |
| `purchase_proposals_pkey` | `CREATE UNIQUE INDEX purchase_proposals_pkey ON assistant.purchase_proposals USING btree (id)` |
| `purchase_proposals_status_idx` | `CREATE INDEX purchase_proposals_status_idx ON assistant.purchase_proposals USING btree (status, created_at DESC)` |

### `assistant.receipt_batches` (table)

| Colonne | Type | Null | Défaut / génération | Note |
|---|---|---|---|---|
| `id` | uuid | non | gen_random_uuid() |  |
| `receipt_ref` | text | non |  |  |
| `owner_sub` | text | non |  |  |
| `source_format` | text | non |  |  |
| `source_name` | text | oui |  |  |
| `source_sha256` | text | non |  |  |
| `state` | text | non | 'extracted'::text |  |
| `mode` | text | non | 'review'::text |  |
| `policy_snapshot` | jsonb | oui |  |  |
| `correlation_id` | text | oui |  |  |
| `created_at` | timestamp with time zone | non | now() |  |
| `updated_at` | timestamp with time zone | non | now() |  |

| Contrainte | Type | Définition |
|---|---|---|
| `receipt_batches_mode_check` | CHECK | `CHECK ((mode = ANY (ARRAY['review'::text, 'auto'::text])))` |
| `receipt_batches_receipt_ref_check` | CHECK | `CHECK (((length(btrim(receipt_ref)) >= 3) AND (length(btrim(receipt_ref)) <= 80)))` |
| `receipt_batches_source_format_check` | CHECK | `CHECK ((source_format = ANY (ARRAY['json'::text, 'csv'::text, 'xlsx'::text])))` |
| `receipt_batches_state_check` | CHECK | `CHECK ((state = ANY (ARRAY['extracted'::text, 'validated'::text, 'applying'::text, 'applied'::text, 'partial'::text, 'rejected'::text, 'cancelled'::text])))` |
| `receipt_batches_pkey` | PRIMARY KEY | `PRIMARY KEY (id)` |
| `receipt_batches_receipt_ref_key` | UNIQUE | `UNIQUE (receipt_ref)` |

| Index | Définition |
|---|---|
| `receipt_batches_pkey` | `CREATE UNIQUE INDEX receipt_batches_pkey ON assistant.receipt_batches USING btree (id)` |
| `receipt_batches_receipt_ref_key` | `CREATE UNIQUE INDEX receipt_batches_receipt_ref_key ON assistant.receipt_batches USING btree (receipt_ref)` |

### `assistant.receipt_lines` (table)

| Colonne | Type | Null | Défaut / génération | Note |
|---|---|---|---|---|
| `id` | uuid | non | gen_random_uuid() |  |
| `batch_id` | uuid | non |  |  |
| `line_no` | integer | non |  |  |
| `line_ref` | text | non |  |  |
| `raw` | jsonb | non |  |  |
| `normalized` | jsonb | oui |  |  |
| `status` | text | non | 'extracted'::text |  |
| `reason` | text | oui |  |  |
| `idempotency_key` | text | non |  |  |
| `effect` | jsonb | oui |  |  |
| `applied_by` | text | oui |  |  |
| `applied_at` | timestamp with time zone | oui |  |  |
| `attempts` | integer | non | 0 |  |
| `last_attempt_at` | timestamp with time zone | oui |  |  |

| Contrainte | Type | Définition |
|---|---|---|
| `receipt_lines_attempts_check` | CHECK | `CHECK ((attempts >= 0))` |
| `receipt_lines_status_check` | CHECK | `CHECK ((status = ANY (ARRAY['extracted'::text, 'valid'::text, 'pending'::text, 'rejected'::text, 'duplicate'::text, 'applying'::text, 'applied'::text, 'failed'::text])))` |
| `receipt_lines_batch_id_fkey` | FOREIGN KEY (interne) | `FOREIGN KEY (batch_id) REFERENCES assistant.receipt_batches(id) ON DELETE CASCADE` |
| `receipt_lines_pkey` | PRIMARY KEY | `PRIMARY KEY (id)` |
| `receipt_lines_batch_id_line_ref_key` | UNIQUE | `UNIQUE (batch_id, line_ref)` |
| `receipt_lines_idempotency_key_key` | UNIQUE | `UNIQUE (idempotency_key)` |

| Index | Définition |
|---|---|
| `receipt_lines_batch_id_line_ref_key` | `CREATE UNIQUE INDEX receipt_lines_batch_id_line_ref_key ON assistant.receipt_lines USING btree (batch_id, line_ref)` |
| `receipt_lines_batch_idx` | `CREATE INDEX receipt_lines_batch_idx ON assistant.receipt_lines USING btree (batch_id, line_no)` |
| `receipt_lines_idempotency_key_key` | `CREATE UNIQUE INDEX receipt_lines_idempotency_key_key ON assistant.receipt_lines USING btree (idempotency_key)` |
| `receipt_lines_pkey` | `CREATE UNIQUE INDEX receipt_lines_pkey ON assistant.receipt_lines USING btree (id)` |

### `assistant.receipt_policy` (table)

| Colonne | Type | Null | Défaut / génération | Note |
|---|---|---|---|---|
| `id` | smallint | non | 1 |  |
| `auto_apply_enabled` | boolean | non | false |  |
| `allowed_roles` | text[] | non | ARRAY['admin'::text] |  |
| `allowed_warehouses` | bigint[] | non | ARRAY[]::bigint[] |  |
| `allowed_formats` | text[] | non | ARRAY['json'::text, 'csv'::text] |  |
| `max_lines` | integer | non | 200 |  |
| `max_quantity_per_line` | integer | non | 50 |  |
| `max_total_quantity` | integer | non | 500 |  |
| `updated_by` | text | oui |  |  |
| `updated_at` | timestamp with time zone | non | now() |  |

| Contrainte | Type | Définition |
|---|---|---|
| `receipt_policy_id_check` | CHECK | `CHECK ((id = 1))` |
| `receipt_policy_max_lines_check` | CHECK | `CHECK (((max_lines >= 1) AND (max_lines <= 5000)))` |
| `receipt_policy_max_quantity_per_line_check` | CHECK | `CHECK (((max_quantity_per_line >= 1) AND (max_quantity_per_line <= 100000)))` |
| `receipt_policy_max_total_quantity_check` | CHECK | `CHECK (((max_total_quantity >= 1) AND (max_total_quantity <= 1000000)))` |
| `receipt_policy_pkey` | PRIMARY KEY | `PRIMARY KEY (id)` |

| Index | Définition |
|---|---|
| `receipt_policy_pkey` | `CREATE UNIQUE INDEX receipt_policy_pkey ON assistant.receipt_policy USING btree (id)` |

### `assistant.report_files` (table)

| Colonne | Type | Null | Défaut / génération | Note |
|---|---|---|---|---|
| `report_id` | uuid | non |  |  |
| `format` | text | non |  |  |
| `content` | bytea | non |  |  |
| `sha256` | text | non |  |  |
| `verified` | boolean | non | false |  |
| `verification` | text | oui |  |  |
| `created_at` | timestamp with time zone | non | now() |  |

| Contrainte | Type | Définition |
|---|---|---|
| `report_files_format_check` | CHECK | `CHECK ((format = ANY (ARRAY['json'::text, 'csv'::text, 'md'::text, 'xlsx'::text])))` |
| `report_files_report_id_fkey` | FOREIGN KEY (interne) | `FOREIGN KEY (report_id) REFERENCES assistant.reports(id) ON DELETE CASCADE` |
| `report_files_pkey` | PRIMARY KEY | `PRIMARY KEY (report_id, format)` |

| Index | Définition |
|---|---|
| `report_files_pkey` | `CREATE UNIQUE INDEX report_files_pkey ON assistant.report_files USING btree (report_id, format)` |

### `assistant.reports` (table)

| Colonne | Type | Null | Défaut / génération | Note |
|---|---|---|---|---|
| `id` | uuid | non | gen_random_uuid() |  |
| `owner_sub` | text | non |  |  |
| `kind` | text | non |  |  |
| `trigger` | text | non | 'user'::text |  |
| `period_start` | timestamp with time zone | non |  |  |
| `period_end` | timestamp with time zone | non |  |  |
| `timezone` | text | non |  |  |
| `filters` | jsonb | non | '{}'::jsonb |  |
| `content` | jsonb | non |  |  |
| `sources` | jsonb | non | '[]'::jsonb |  |
| `unavailable` | jsonb | non | '[]'::jsonb |  |
| `correlation_id` | text | oui |  |  |
| `generated_at` | timestamp with time zone | non | now() |  |

| Contrainte | Type | Définition |
|---|---|---|
| `reports_kind_check` | CHECK | `CHECK ((kind = ANY (ARRAY['daily'::text, 'weekly'::text, 'on_demand'::text])))` |
| `reports_trigger_check` | CHECK | `CHECK ((trigger = ANY (ARRAY['user'::text, 'schedule'::text, 'event'::text])))` |
| `reports_pkey` | PRIMARY KEY | `PRIMARY KEY (id)` |
| `reports_owner_sub_kind_trigger_period_start_period_end_filt_key` | UNIQUE | `UNIQUE (owner_sub, kind, trigger, period_start, period_end, filters)` |

| Index | Définition |
|---|---|
| `reports_owner_idx` | `CREATE INDEX reports_owner_idx ON assistant.reports USING btree (owner_sub, generated_at DESC)` |
| `reports_owner_sub_kind_trigger_period_start_period_end_filt_key` | `CREATE UNIQUE INDEX reports_owner_sub_kind_trigger_period_start_period_end_filt_key ON assistant.reports USING btree (owner_sub, kind, trigger, period_start, period_end, filters)` |
| `reports_pkey` | `CREATE UNIQUE INDEX reports_pkey ON assistant.reports USING btree (id)` |

### `assistant.tasks` (table)

| Colonne | Type | Null | Défaut / génération | Note |
|---|---|---|---|---|
| `id` | uuid | non | gen_random_uuid() |  |
| `conversation_id` | uuid | non |  |  |
| `owner_sub` | text | non |  |  |
| `state` | text | non | 'queued'::text |  |
| `steps` | jsonb | non | '[]'::jsonb |  |
| `result` | jsonb | oui |  |  |
| `error` | text | oui |  |  |
| `created_at` | timestamp with time zone | non | now() |  |
| `updated_at` | timestamp with time zone | non | now() |  |
| `audience` | text | non | 'staff'::text |  |
| `correlation_id` | text | oui |  |  |
| `step_count` | integer | non | 0 |  |
| `tokens_in` | integer | non | 0 |  |
| `tokens_out` | integer | non | 0 |  |
| `resume_count` | integer | non | 0 |  |
| `limits` | jsonb | oui |  |  |

| Contrainte | Type | Définition |
|---|---|---|
| `tasks_audience_check` | CHECK | `CHECK ((audience = ANY (ARRAY['staff'::text, 'customer'::text])))` |
| `tasks_state_check` | CHECK | `CHECK ((state = ANY (ARRAY['queued'::text, 'running'::text, 'awaiting_approval'::text, 'done'::text, 'partial'::text, 'failed'::text, 'cancelled'::text, 'interrupted'::text])))` |
| `tasks_conversation_id_fkey` | FOREIGN KEY (interne) | `FOREIGN KEY (conversation_id) REFERENCES assistant.conversations(id) ON DELETE CASCADE` |
| `tasks_pkey` | PRIMARY KEY | `PRIMARY KEY (id)` |

| Index | Définition |
|---|---|
| `tasks_conversation_idx` | `CREATE INDEX tasks_conversation_idx ON assistant.tasks USING btree (conversation_id, created_at)` |
| `tasks_pkey` | `CREATE UNIQUE INDEX tasks_pkey ON assistant.tasks USING btree (id)` |
| `tasks_state_idx` | `CREATE INDEX tasks_state_idx ON assistant.tasks USING btree (state) WHERE (state = ANY (ARRAY['queued'::text, 'running'::text, 'awaiting_approval'::text, 'interrupted'::text]))` |

### `assistant.tool_calls` (table)

| Colonne | Type | Null | Défaut / génération | Note |
|---|---|---|---|---|
| `id` | bigint | non | identity (always) |  |
| `task_id` | uuid | non |  |  |
| `conversation_id` | uuid | non |  |  |
| `name` | text | non |  |  |
| `args` | jsonb | non | '{}'::jsonb |  |
| `status` | text | non |  |  |
| `source` | jsonb | oui |  |  |
| `result_summary` | text | oui |  |  |
| `duration_ms` | integer | oui |  |  |
| `created_at` | timestamp with time zone | non | now() |  |
| `correlation_id` | text | oui |  |  |
| `idempotency_key` | text | oui |  |  |

| Contrainte | Type | Définition |
|---|---|---|
| `tool_calls_result_summary_check` | CHECK | `CHECK (((result_summary IS NULL) OR (length(result_summary) <= 2000)))` |
| `tool_calls_status_check` | CHECK | `CHECK ((status = ANY (ARRAY['ok'::text, 'denied'::text, 'error'::text])))` |
| `tool_calls_conversation_id_fkey` | FOREIGN KEY (interne) | `FOREIGN KEY (conversation_id) REFERENCES assistant.conversations(id) ON DELETE CASCADE` |
| `tool_calls_task_id_fkey` | FOREIGN KEY (interne) | `FOREIGN KEY (task_id) REFERENCES assistant.tasks(id) ON DELETE CASCADE` |
| `tool_calls_pkey` | PRIMARY KEY | `PRIMARY KEY (id)` |

| Index | Définition |
|---|---|
| `tool_calls_pkey` | `CREATE UNIQUE INDEX tool_calls_pkey ON assistant.tool_calls USING btree (id)` |

### `assistant.ui_actions` (table)

| Colonne | Type | Null | Défaut / génération | Note |
|---|---|---|---|---|
| `action_id` | uuid | non | gen_random_uuid() |  |
| `conversation_id` | uuid | non |  |  |
| `task_id` | uuid | oui |  |  |
| `owner_sub` | text | non |  |  |
| `type` | text | non |  |  |
| `route_id` | text | non |  |  |
| `params` | jsonb | non | '{}'::jsonb |  |
| `state` | text | non | 'authorized'::text |  |
| `idempotency_key` | text | non |  |  |
| `expires_at` | timestamp with time zone | non |  |  |
| `created_at` | timestamp with time zone | non | now() |  |
| `acked_at` | timestamp with time zone | oui |  |  |
| `ack_detail` | text | oui |  |  |

| Contrainte | Type | Définition |
|---|---|---|
| `ui_actions_ack_detail_check` | CHECK | `CHECK (((ack_detail IS NULL) OR (length(ack_detail) <= 500)))` |
| `ui_actions_state_check` | CHECK | `CHECK ((state = ANY (ARRAY['proposed'::text, 'authorized'::text, 'sent'::text, 'executed'::text, 'failed'::text, 'cancelled'::text])))` |
| `ui_actions_type_check` | CHECK | `CHECK ((type = ANY (ARRAY['navigate'::text, 'apply_filters'::text, 'open_detail'::text, 'prefill_draft'::text, 'highlight_section'::text])))` |
| `ui_actions_conversation_id_fkey` | FOREIGN KEY (interne) | `FOREIGN KEY (conversation_id) REFERENCES assistant.conversations(id) ON DELETE CASCADE` |
| `ui_actions_task_id_fkey` | FOREIGN KEY (interne) | `FOREIGN KEY (task_id) REFERENCES assistant.tasks(id) ON DELETE SET NULL` |
| `ui_actions_pkey` | PRIMARY KEY | `PRIMARY KEY (action_id)` |
| `ui_actions_conversation_id_idempotency_key_key` | UNIQUE | `UNIQUE (conversation_id, idempotency_key)` |

| Index | Définition |
|---|---|
| `ui_actions_conversation_id_idempotency_key_key` | `CREATE UNIQUE INDEX ui_actions_conversation_id_idempotency_key_key ON assistant.ui_actions USING btree (conversation_id, idempotency_key)` |
| `ui_actions_owner_idx` | `CREATE INDEX ui_actions_owner_idx ON assistant.ui_actions USING btree (owner_sub, created_at DESC)` |
| `ui_actions_pkey` | `CREATE UNIQUE INDEX ui_actions_pkey ON assistant.ui_actions USING btree (action_id)` |

### `assistant.user_preferences` (table)

| Colonne | Type | Null | Défaut / génération | Note |
|---|---|---|---|---|
| `owner_sub` | text | non |  |  |
| `audience` | text | non |  |  |
| `key` | text | non |  |  |
| `value` | text | non |  |  |
| `updated_at` | timestamp with time zone | non | now() |  |

| Contrainte | Type | Définition |
|---|---|---|
| `user_preferences_audience_check` | CHECK | `CHECK ((audience = ANY (ARRAY['staff'::text, 'customer'::text])))` |
| `user_preferences_key_check` | CHECK | `CHECK ((key = ANY (ARRAY['language'::text, 'report_period'::text, 'report_format'::text, 'detail_level'::text])))` |
| `user_preferences_value_check` | CHECK | `CHECK ((length(value) <= 80))` |
| `user_preferences_pkey` | PRIMARY KEY | `PRIMARY KEY (owner_sub, audience, key)` |

| Index | Définition |
|---|---|
| `user_preferences_pkey` | `CREATE UNIQUE INDEX user_preferences_pkey ON assistant.user_preferences USING btree (owner_sub, audience, key)` |

### Triggers

| Table | Trigger | Définition |
|---|---|---|
| `conversations` | `conversations_touch` | `CREATE TRIGGER conversations_touch BEFORE UPDATE ON assistant.conversations FOR EACH ROW EXECUTE FUNCTION assistant.touch_updated_at()` |
| `purchase_proposals` | `purchase_proposals_touch` | `CREATE TRIGGER purchase_proposals_touch BEFORE UPDATE ON assistant.purchase_proposals FOR EACH ROW EXECUTE FUNCTION assistant.touch_updated_at()` |
| `receipt_batches` | `receipt_batches_touch` | `CREATE TRIGGER receipt_batches_touch BEFORE UPDATE ON assistant.receipt_batches FOR EACH ROW EXECUTE FUNCTION assistant.touch_updated_at()` |
| `tasks` | `tasks_touch` | `CREATE TRIGGER tasks_touch BEFORE UPDATE ON assistant.tasks FOR EACH ROW EXECUTE FUNCTION assistant.touch_updated_at()` |

## MongoDB `reloop_catalog` — catalog-service (propriétaire exclusif)

Utilisateurs : `catalog_owner` (dbOwner : init, seeds, migrations) / `catalog_svc` (rôle personnalisé `reloop_catalog_app` : find/insert/update/remove sur `catalog`, find/insert/update sur `counters` ; ni index, ni collMod, ni drop).

### Collection `catalog`

Validation : `strict` / action `error`.

| Champ | Type BSON | Obligatoire | Contraintes |
|---|---|---|---|
| `_id` | objectId | oui |  |
| `product_id` | int/long | oui | {"minimum": 1} |
| `sku` | string | oui | {"pattern": "^[A-Z0-9][A-Z0-9-]{2,63}$"} |
| `name` | string | oui | {"minLength": 1, "maxLength": 200} |
| `category` | string | oui | {"pattern": "^[a-z][a-z0-9_]{1,39}$"} |
| `nature` | string | non | {"pattern": "^[a-z][a-z0-9_]{1,39}$"} |
| `images_curated` | bool | non |  |
| `description` | string | oui | {"maxLength": 5000} |
| `tags` | array | oui | {"uniqueItems": true} |
| `price_cents` | int/long | oui | {"minimum": 0} |
| `currency` | enum | oui | {"enum": ["EUR"]} |
| `status` | enum | oui | {"enum": ["active", "inactive"]} |
| `lifecycle` | enum | oui | {"enum": ["draft", "published"]} |
| `condition` | enum | non | {"enum": ["refurbished", "reused_tested", "new_surplus", "used"]} |
| `sector` | string | non | {"pattern": "^[a-z][a-z0-9_]{1,39}$"} |
| `equipment_family` | string | non | {"maxLength": 120} |
| `brand` | string | non | {"maxLength": 80} |
| `manufacturer_ref` | string | non | {"maxLength": 80} |
| `attributes` | object | oui |  |
| `compatibility` | array | non |  |
| `images` | array | oui |  |
| `documents` | array | oui |  |
| `published_at` | date/null | non |  |
| `archived_at` | date/null | non |  |
| `created_at` | date | oui |  |
| `updated_at` | date | oui |  |
| `indexed_at` | date/null | non |  |
| `version` | int/long | oui | {"minimum": 1} |
| `is_synthetic` | bool | non |  |

Attributs obligatoires par catégorie (`anyOf`) :

- `pump` : `voltage`, `flow_rate`, `pressure`, `dimensions`
- `electronic_board` : `manufacturer_reference`, `connectors`, `revision`
- `motor` : `voltage`, `power_w`, `rotation_speed_rpm`
- `sensor` : `measurement_type`, `range`, `power_supply`
- `accessory` : `accessory_type`
- autre catégorie (référentiel) : aucun attribut imposé par la base

| Index | Clé | Options |
|---|---|---|
| `_id_` | `{'_id': 1}` |  |
| `product_id_unique` | `{'product_id': 1}` | {"unique": true} |
| `sku_unique` | `{'sku': 1}` | {"unique": true} |
| `text_name_description` | `{'_fts': 'text', '_ftsx': 1}` | {"weights": {"description": 1, "name": 10}, "default_language": "french"} |
| `category_status_lifecycle_name` | `{'category': 1, 'status': 1, 'lifecycle': 1, 'name': 1}` |  |
| `status_price` | `{'status': 1, 'price_cents': 1}` |  |
| `tags` | `{'tags': 1}` |  |
| `sector_category_status_name` | `{'sector': 1, 'category': 1, 'status': 1, 'name': 1}` |  |
| `manufacturer_ref` | `{'manufacturer_ref': 1}` |  |
| `brand` | `{'brand': 1}` |  |
| `images_library_id` | `{'images.library_id': 1}` |  |

### Collection `counters`

Validation : `strict` / action `error`.

| Champ | Type BSON | Obligatoire | Contraintes |
|---|---|---|---|
| `_id` | string | oui |  |
| `seq` | long | oui | {"minimum": 0} |

| Index | Clé | Options |
|---|---|---|
| `_id_` | `{'_id': 1}` |  |

## Références externes (liens applicatifs, sans contrainte SQL ni FK Mongo)

| Depuis | Colonne / champ | Vers | Vérifié par |
|---|---|---|---|
| `orders.order_items` | `product_id` | `reloop_catalog.catalog.product_id` | orders-service, via l'API catalogue (GraphQL) avant création de commande |
| `inventory.stock`, `inventory.reservation_items`, `inventory.stock_movements` | `product_id` | `reloop_catalog.catalog.product_id` | stock-service, à la réception de stock (la création de produit appelle `POST /v1/inventory`) |
| `inventory.reservations` | `order_id` | `orders.orders.id` | stock-service, lien porté par la requête de réservation |
| `payments.payments` | `order_id` | `orders.orders.id` | payment-service, lien porté par la requête de paiement |
| `orders.saga_instances` | `reservation_id`, `payment_id` | `inventory.reservations.id`, `payments.payments.id` | orders-service (identifiants rendus par les API) |
| `orders.customers` | `auth_issuer`, `auth_subject` | utilisateur Keycloak (claim `iss`, `sub`) | orders-service, depuis le jeton validé ; jamais depuis un corps de requête |

Aucune jointure SQL ni FK ne traverse un schéma (testé : `test_no_foreign_key_crosses_a_schema`).

