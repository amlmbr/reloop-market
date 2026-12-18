-- E-mails au client (file d'envoi, écrite dans la même transaction que l'événement métier) et dernière position connue du livreur pendant une livraison.
CREATE TABLE customer_emails (
    order_id        BIGINT      NOT NULL REFERENCES orders (id) ON DELETE CASCADE,
    kind            TEXT        NOT NULL,
    recipient       TEXT        NOT NULL,
    language        TEXT        NOT NULL,
    status          TEXT        NOT NULL DEFAULT 'PENDING',
    attempts        INTEGER     NOT NULL DEFAULT 0,
    next_attempt_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    created_at      TIMESTAMPTZ NOT NULL DEFAULT now(),
    sent_at         TIMESTAMPTZ,
    last_error      TEXT,
    PRIMARY KEY (order_id, kind),
    CONSTRAINT customer_emails_kind CHECK (kind IN ('ORDER_CONFIRMED', 'PARCEL_PICKED_UP')),
    CONSTRAINT customer_emails_status CHECK (status IN ('PENDING', 'SENT', 'FAILED')),
    CONSTRAINT customer_emails_language CHECK (language IN ('fr', 'en'))
);
CREATE INDEX customer_emails_due ON customer_emails (next_attempt_at) WHERE status = 'PENDING';
COMMENT ON TABLE customer_emails IS 'Un e-mail au plus par commande et par événement (clé primaire) : un rejeu ne renvoie rien.';
GRANT SELECT, INSERT, UPDATE ON customer_emails TO orders_svc;

CREATE TABLE courier_positions (
    shipment_id BIGINT           PRIMARY KEY REFERENCES shipments (id) ON DELETE CASCADE,
    latitude    DOUBLE PRECISION NOT NULL,
    longitude   DOUBLE PRECISION NOT NULL,
    accuracy_m  INTEGER,
    simulated   BOOLEAN          NOT NULL DEFAULT FALSE,
    recorded_at TIMESTAMPTZ      NOT NULL DEFAULT now(),
    CONSTRAINT courier_positions_latitude CHECK (latitude BETWEEN -90 AND 90),
    CONSTRAINT courier_positions_longitude CHECK (longitude BETWEEN -180 AND 180)
);
COMMENT ON TABLE courier_positions IS 'Dernière position seulement (aucun historique de trajet), effacée à la remise du colis.';
GRANT SELECT, INSERT, UPDATE, DELETE ON courier_positions TO orders_svc;
