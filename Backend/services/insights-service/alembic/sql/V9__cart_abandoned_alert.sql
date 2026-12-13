-- Nouvelle règle d'alerte « panier abandonné » (ADR-039) : CART_ABANDONED.
-- Une migration ne modifie jamais une migration déjà appliquée : les contraintes qui énumèrent les types d'alerte sont remplacées ici, dans l'ordre des dépendances.
-- Propriétaire : Spark seulement (aucune implémentation Flink) ; équipe responsable : « sales » (les ventes relancent le client).
ALTER TABLE alerts            DROP CONSTRAINT alerts_alert_type_check;
ALTER TABLE alerts            ADD  CONSTRAINT alerts_alert_type_check
    CHECK (alert_type IN ('LOW_STOCK', 'WAREHOUSE_SATURATION', 'PAYMENT_FAILURE', 'ORDER_SPIKE', 'CART_ABANDONED'));

ALTER TABLE alert_incidents   DROP CONSTRAINT alert_incidents_alert_type_check;
ALTER TABLE alert_incidents   ADD  CONSTRAINT alert_incidents_alert_type_check
    CHECK (alert_type IN ('LOW_STOCK', 'WAREHOUSE_SATURATION', 'PAYMENT_FAILURE', 'ORDER_SPIKE', 'CART_ABANDONED'));

ALTER TABLE alert_subscriptions DROP CONSTRAINT alert_subscriptions_types_valid;
ALTER TABLE alert_subscriptions ADD  CONSTRAINT alert_subscriptions_types_valid
    CHECK (alert_types IS NULL OR alert_types <@ ARRAY['LOW_STOCK', 'WAREHOUSE_SATURATION', 'PAYMENT_FAILURE', 'ORDER_SPIKE', 'CART_ABANDONED']::text[]);

ALTER TABLE alert_rule_engines DROP CONSTRAINT alert_rule_engines_alert_type_check;
ALTER TABLE alert_rule_engines ADD  CONSTRAINT alert_rule_engines_alert_type_check
    CHECK (alert_type IN ('LOW_STOCK', 'WAREHOUSE_SATURATION', 'PAYMENT_FAILURE', 'ORDER_SPIKE', 'CART_ABANDONED'));

ALTER TABLE alerts_shadow     DROP CONSTRAINT alerts_shadow_alert_type_check;
ALTER TABLE alerts_shadow     ADD  CONSTRAINT alerts_shadow_alert_type_check
    CHECK (alert_type IN ('LOW_STOCK', 'WAREHOUSE_SATURATION', 'PAYMENT_FAILURE', 'ORDER_SPIKE', 'CART_ABANDONED'));

INSERT INTO alert_rule_engines (alert_type, owner_engine, reason) VALUES
    ('CART_ABANDONED', 'SPARK', 'règle de session : panier sans activité depuis 30 minutes et sans commande ensuite, évaluée par Spark (ADR-039)');
INSERT INTO alert_rule_ownership (alert_type, responsible_team, eligible_engines, fallback_engine, rationale, decided_by) VALUES
    ('CART_ABANDONED', 'sales', ARRAY['SPARK'], 'SPARK',
     'Règle de session (dernier panier d''un client sans commande ensuite) : portée par Spark seulement, aucune implémentation Flink (ADR-039).', 'migration');
