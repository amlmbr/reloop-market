-- orders-service : offres de vente croisée (« acheté avec ») et trace de la remise sur chaque ligne de commande.
-- Les paires viennent du modèle de recommandation (repairs-service), publiées par un administrateur ; le PRIX est calculé ici.

CREATE TABLE cross_sell_offers (
    trigger_product_id INTEGER          NOT NULL CHECK (trigger_product_id > 0),   -- produit acheté (référence externe)
    offered_product_id INTEGER          NOT NULL CHECK (offered_product_id > 0),   -- produit remisé (référence externe)
    discount_percent   SMALLINT         NOT NULL CHECK (discount_percent BETWEEN 1 AND 30),
    score              DOUBLE PRECISION NOT NULL,
    model_version      TEXT             NOT NULL,
    active             BOOLEAN          NOT NULL DEFAULT TRUE,
    published_by       TEXT             NOT NULL,
    published_at       TIMESTAMPTZ      NOT NULL DEFAULT now(),
    PRIMARY KEY (trigger_product_id, offered_product_id),
    CONSTRAINT cross_sell_offers_distinct CHECK (trigger_product_id <> offered_product_id)
);
COMMENT ON TABLE cross_sell_offers IS 'Remises « acheté avec » publiées. Une publication désactive les précédentes (aucune suppression).';

ALTER TABLE order_items
    ADD COLUMN discount_percent      SMALLINT NOT NULL DEFAULT 0 CHECK (discount_percent BETWEEN 0 AND 30),
    ADD COLUMN list_unit_price_cents BIGINT,
    ADD CONSTRAINT order_items_list_price_check CHECK (list_unit_price_cents IS NULL OR list_unit_price_cents >= unit_price_cents);
COMMENT ON COLUMN order_items.list_unit_price_cents IS 'Prix catalogue avant remise ; NULL pour les commandes antérieures aux remises.';
