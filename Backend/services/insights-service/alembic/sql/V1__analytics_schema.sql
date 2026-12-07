-- Schéma analytics : projections calculées par le pipeline Spark (incrément 4), lues par insights-service.
-- Règle : AUCUNE table d'un autre service n'est lue ; ces tables ne sont alimentées QUE par le pipeline (rôle analytics_writer),
-- de façon idempotente (clé naturelle + upsert) : rejouer un lot ne change pas le résultat.

CREATE TABLE sales_by_minute (
    window_start   TIMESTAMPTZ PRIMARY KEY,
    orders         INTEGER     NOT NULL CHECK (orders >= 0),
    revenue_cents  BIGINT      NOT NULL CHECK (revenue_cents >= 0),
    items          INTEGER     NOT NULL CHECK (items >= 0),
    updated_at     TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE payments_by_minute (
    window_start          TIMESTAMPTZ PRIMARY KEY,
    succeeded             INTEGER     NOT NULL CHECK (succeeded >= 0),
    declined              INTEGER     NOT NULL CHECK (declined >= 0),
    succeeded_cents       BIGINT      NOT NULL CHECK (succeeded_cents >= 0),
    updated_at            TIMESTAMPTZ NOT NULL DEFAULT now()
);

-- Niveau de stock reconstruit à partir des DELTAS de mouvements (jamais d'instantané) : recalculé en entier pour les clés touchées.
CREATE TABLE stock_levels (
    product_id     INTEGER     NOT NULL,
    warehouse_id   BIGINT      NOT NULL,
    on_hand        INTEGER     NOT NULL,
    reserved       INTEGER     NOT NULL,
    available      INTEGER     GENERATED ALWAYS AS (on_hand - reserved) STORED,
    last_event_at  TIMESTAMPTZ NOT NULL,
    updated_at     TIMESTAMPTZ NOT NULL DEFAULT now(),
    PRIMARY KEY (product_id, warehouse_id)
);

CREATE TABLE alerts (
    alert_key      TEXT        PRIMARY KEY,   -- déterministe : le même fait produit la même clé (idempotence)
    alert_type     TEXT        NOT NULL CHECK (alert_type IN ('LOW_STOCK', 'WAREHOUSE_SATURATION', 'PAYMENT_FAILURE', 'ORDER_SPIKE')),
    severity       TEXT        NOT NULL CHECK (severity IN ('INFO', 'WARNING', 'CRITICAL')),
    subject        TEXT,
    message        TEXT        NOT NULL,
    raised_at      TIMESTAMPTZ NOT NULL,      -- temps événementiel du fait déclencheur
    last_seen_at   TIMESTAMPTZ NOT NULL DEFAULT now(),
    active         BOOLEAN     NOT NULL DEFAULT TRUE
);
CREATE INDEX alerts_active_idx ON alerts (raised_at DESC) WHERE active;

-- Fraîcheur et compteurs de qualité par requête de streaming (un enregistrement par pipeline).
CREATE TABLE pipeline_status (
    pipeline          TEXT        PRIMARY KEY,
    last_batch_id     BIGINT      NOT NULL,
    last_event_time   TIMESTAMPTZ,
    processed_at      TIMESTAMPTZ NOT NULL DEFAULT now(),
    events_valid      BIGINT      NOT NULL DEFAULT 0,
    events_invalid    BIGINT      NOT NULL DEFAULT 0,
    events_duplicate  BIGINT      NOT NULL DEFAULT 0,
    events_late       BIGINT      NOT NULL DEFAULT 0
);

COMMENT ON TABLE sales_by_minute IS 'Commandes créées par minute (temps événementiel UTC), issues des événements order.created dédupliqués.';
COMMENT ON TABLE stock_levels IS 'Stock reconstruit depuis les deltas stock.movement ; available = on_hand - reserved (colonne générée).';
COMMENT ON TABLE alerts IS 'Alertes calculées par le pipeline ; active=false quand la condition a disparu.';
COMMENT ON TABLE pipeline_status IS 'Dernier lot traité par chaque requête de streaming : fraîcheur et compteurs (valides, invalides, doublons, retards).';
