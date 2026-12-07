-- Clé d'idempotence du chat (assistant interne et client) : jusque-là gardée en mémoire, donc perdue au redémarrage.
CREATE TABLE chat_submissions (
    owner_sub        TEXT        NOT NULL,
    audience         TEXT        NOT NULL CHECK (audience IN ('staff', 'customer')),
    idem_key         TEXT        NOT NULL,
    request_hash     CHAR(64)    NOT NULL,
    task_id          UUID        REFERENCES tasks (id) ON DELETE CASCADE,   -- NULL tant que la demande est en cours de prise en charge
    conversation_id  UUID,
    created_at       TIMESTAMPTZ NOT NULL DEFAULT now(),
    expires_at       TIMESTAMPTZ NOT NULL DEFAULT now() + interval '24 hours',
    PRIMARY KEY (owner_sub, audience, idem_key)
);
CREATE INDEX chat_submissions_expires_idx ON chat_submissions (expires_at);
