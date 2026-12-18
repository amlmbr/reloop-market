-- Copie « boîte réelle » d'un e-mail client (démonstration) : état propre, distinct de la capture locale. Un échec n'est pas rejoué en boucle.
ALTER TABLE customer_emails ADD COLUMN real_status  TEXT;
ALTER TABLE customer_emails ADD COLUMN real_sent_at TIMESTAMPTZ;
ALTER TABLE customer_emails ADD CONSTRAINT customer_emails_real_status CHECK (real_status IS NULL OR real_status IN ('SENT', 'FAILED', 'SKIPPED_LIMIT'));
CREATE INDEX customer_emails_real_sent ON customer_emails (real_sent_at) WHERE real_status = 'SENT';
