-- payment-service : schéma `payments` (propriétaire : payments_owner, exécution : payments_svc).
-- Paiement SIMULÉ (provider = 'SIMULATED'). Aucune donnée de carte bancaire n'est stockée.
-- order_id est une référence externe (orders.orders) : aucune FK hors de ce schéma.

CREATE FUNCTION touch_updated_at() RETURNS trigger
LANGUAGE plpgsql AS $$
BEGIN
    IF NEW.updated_at IS NOT DISTINCT FROM OLD.updated_at THEN
        NEW.updated_at := now();
    END IF;
    RETURN NEW;
END $$;

-- Un enregistrement de paiement par commande ; les essais successifs vivent dans payment_attempts.
-- UNKNOWN = résultat non connu (timeout / réponse perdue) : ce n'est PAS un refus ; on consulte le résultat.
CREATE TABLE payments (
    id                  UUID PRIMARY KEY,
    order_id            BIGINT      NOT NULL UNIQUE,
    amount_cents        BIGINT      NOT NULL CHECK (amount_cents > 0),
    currency            CHAR(3)     NOT NULL DEFAULT 'EUR' CHECK (currency = upper(currency)),
    status              TEXT        NOT NULL DEFAULT 'PENDING',
    provider            TEXT        NOT NULL DEFAULT 'SIMULATED' CHECK (provider = 'SIMULATED'),
    provider_reference  TEXT UNIQUE,
    version             BIGINT      NOT NULL DEFAULT 0,
    created_at          TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at          TIMESTAMPTZ NOT NULL DEFAULT now(),
    CONSTRAINT payments_status_valid CHECK (status IN ('PENDING','SUCCEEDED','DECLINED','UNKNOWN')),
    CONSTRAINT payments_succeeded_has_reference CHECK (status <> 'SUCCEEDED' OR provider_reference IS NOT NULL)
);
CREATE INDEX payments_status_created_idx ON payments (status, created_at DESC);
CREATE TRIGGER payments_touch BEFORE UPDATE ON payments FOR EACH ROW EXECUTE FUNCTION touch_updated_at();

-- Tentative métier. Une répétition TECHNIQUE (même clé d'idempotence) retombe sur la même ligne.
-- Une nouvelle tentative après refus est une nouvelle ligne avec is_business_retry = TRUE.
CREATE TABLE payment_attempts (
    id                  UUID PRIMARY KEY,
    payment_id          UUID        NOT NULL REFERENCES payments (id),
    attempt_no          INTEGER     NOT NULL CHECK (attempt_no >= 1),
    idem_key            TEXT        NOT NULL,
    is_business_retry   BOOLEAN     NOT NULL DEFAULT FALSE,
    status              TEXT        NOT NULL DEFAULT 'PENDING',
    provider_reference  TEXT,
    decline_reason      TEXT,
    requested_at        TIMESTAMPTZ NOT NULL DEFAULT now(),
    completed_at        TIMESTAMPTZ,
    CONSTRAINT payment_attempts_status_valid CHECK (status IN ('PENDING','SUCCEEDED','DECLINED','UNKNOWN')),
    CONSTRAINT payment_attempts_no_key UNIQUE (payment_id, attempt_no),
    CONSTRAINT payment_attempts_idem_key UNIQUE (payment_id, idem_key),
    CONSTRAINT payment_attempts_retry_flag CHECK (attempt_no > 1 OR NOT is_business_retry),
    CONSTRAINT payment_attempts_declined_reason CHECK (status <> 'DECLINED' OR decline_reason IS NOT NULL)
);
-- Garde-fou contre le double paiement : une seule tentative réussie par paiement.
CREATE UNIQUE INDEX payment_attempts_one_success_idx ON payment_attempts (payment_id) WHERE status = 'SUCCEEDED';

CREATE TABLE idempotency_keys (
    scope            TEXT        NOT NULL,
    actor            TEXT        NOT NULL,
    idem_key         TEXT        NOT NULL,
    request_hash     CHAR(64)    NOT NULL,
    state            TEXT        NOT NULL CHECK (state IN ('IN_PROGRESS','COMPLETED')),
    response_status  INTEGER,
    response_body    JSONB,
    created_at       TIMESTAMPTZ NOT NULL DEFAULT now(),
    expires_at       TIMESTAMPTZ NOT NULL,
    PRIMARY KEY (scope, actor, idem_key),
    CONSTRAINT idem_completed_has_status CHECK (state <> 'COMPLETED' OR response_status IS NOT NULL)
);
CREATE INDEX idempotency_expires_idx ON idempotency_keys (expires_at);

CREATE TABLE outbox_events (
    event_id        UUID PRIMARY KEY,
    event_type      TEXT        NOT NULL,
    schema_version  INTEGER     NOT NULL CHECK (schema_version >= 1),
    aggregate_type  TEXT        NOT NULL,
    aggregate_id    TEXT        NOT NULL,
    correlation_id  TEXT        NOT NULL,
    occurred_at     TIMESTAMPTZ NOT NULL,
    payload         JSONB       NOT NULL,
    created_at      TIMESTAMPTZ NOT NULL DEFAULT now(),
    published_at    TIMESTAMPTZ,
    publish_attempts INTEGER    NOT NULL DEFAULT 0
);
CREATE INDEX outbox_unpublished_idx ON outbox_events (occurred_at, event_id) WHERE published_at IS NULL;
