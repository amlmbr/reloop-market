-- Dernier état CONNU de chaque entrepôt, tel que le portent les événements de mouvement de stock (ADR-036) : capacité et unités présentes APRÈS le mouvement.
-- Mise à jour MONOTONE : un événement plus ancien que celui déjà retenu n'écrase rien (événements désordonnés ou tardifs). `saturated` est calculé PAR LA BASE avec des entiers,
-- exactement comme la vue `warehouse_occupancy` du stock-service : strictement au-dessus de 90 % ; 90 % pile n'est pas une saturation.
CREATE TABLE warehouse_status (
    warehouse_id   BIGINT      PRIMARY KEY,
    capacity_units BIGINT      NOT NULL CHECK (capacity_units > 0),
    used_units     BIGINT      NOT NULL CHECK (used_units >= 0),
    saturated      BOOLEAN     GENERATED ALWAYS AS (used_units * 100 > capacity_units * 90) STORED,
    event_at       TIMESTAMPTZ NOT NULL,                           -- temps événementiel de l'état retenu
    updated_at     TIMESTAMPTZ NOT NULL DEFAULT now()
);
GRANT SELECT, INSERT, UPDATE ON warehouse_status TO analytics_writer;
GRANT SELECT ON warehouse_status TO insights_svc;
