-- payment-service : remboursement SIMULÉ d'un paiement réussi (annulation d'une commande avant la prise en charge par le livreur).
-- Aucun montant réel n'est rendu : le fournisseur est simulé, comme pour le paiement.

ALTER TABLE payments DROP CONSTRAINT payments_status_valid;
ALTER TABLE payments ADD CONSTRAINT payments_status_valid CHECK (status IN ('PENDING','SUCCEEDED','DECLINED','UNKNOWN','REFUNDED'));

ALTER TABLE payments
    ADD COLUMN refunded_at      TIMESTAMPTZ,
    ADD COLUMN refund_reference TEXT UNIQUE,
    ADD COLUMN refund_reason    TEXT,
    ADD CONSTRAINT payments_refund_complete CHECK ((status = 'REFUNDED') = (refunded_at IS NOT NULL AND refund_reference IS NOT NULL));
COMMENT ON COLUMN payments.refund_reason IS 'Code technique du motif (ex. ORDER_CANCELLED) ; le motif détaillé du client reste dans orders.shipments.';
