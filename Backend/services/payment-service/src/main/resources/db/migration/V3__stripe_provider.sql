-- payment-service : fournisseur de paiement réel en MODE TEST (Stripe Checkout) à côté du fournisseur simulé.
-- Aucune donnée de carte n'est reçue ni stockée : le client saisit sa carte sur la page hébergée par le fournisseur ; ici ne vivent que des identifiants
-- (session de paiement, intention de paiement) et l'adresse de la page.

ALTER TABLE payments DROP CONSTRAINT payments_provider_check;
ALTER TABLE payments ADD CONSTRAINT payments_provider_valid CHECK (provider IN ('SIMULATED','STRIPE'));

ALTER TABLE payments
    ADD COLUMN checkout_session_id  TEXT UNIQUE,
    ADD COLUMN checkout_url         TEXT,
    ADD COLUMN checkout_expires_at  TIMESTAMPTZ,
    ADD CONSTRAINT payments_checkout_complete CHECK ((checkout_session_id IS NULL) = (checkout_url IS NULL AND checkout_expires_at IS NULL));
COMMENT ON COLUMN payments.checkout_session_id IS 'Identifiant de la session de paiement chez le fournisseur (cs_test_…) ; vide pour le paiement simulé.';
COMMENT ON COLUMN payments.provider_reference IS 'Simulé : SIM-… ; Stripe : identifiant de l''intention de paiement (pi_…) une fois le paiement réussi.';
