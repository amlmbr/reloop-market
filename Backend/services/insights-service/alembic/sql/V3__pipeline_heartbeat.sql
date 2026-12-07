-- Signe de vie du pipeline : mis à jour à CHAQUE déclenchement d'une requête de streaming, même sans donnée (lot vide).
-- processed_at = dernier lot AVEC données ; heartbeat_at = le pipeline tourne. Sans trafic, seul le second reste récent.
ALTER TABLE pipeline_status ADD COLUMN heartbeat_at TIMESTAMPTZ;
COMMENT ON COLUMN pipeline_status.heartbeat_at IS 'Dernier signe de vie de la requête (listener Spark) ; last_batch_id = -1 tant qu''aucun lot n''a traité de données.';
