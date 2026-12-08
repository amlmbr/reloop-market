-- Index du flux gRPC StreamStockMovements : il lit le journal par paquets après un curseur (occurred_at, id). Sans lui, chaque paquet
-- retrierait tous les mouvements restants. Créé sur la table partitionnée, il l'est aussi sur chaque partition (actuelle et future).
CREATE INDEX stock_movements_stream_idx ON stock_movements (occurred_at, id);
