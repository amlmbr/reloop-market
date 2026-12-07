-- Offsets Kafka déjà copiés dans la zone raw, par partition : permet de mesurer le RETARD du pipeline (offset de fin Kafka − offset ingéré)
-- et le débit d'ingestion, exposés en métriques Prometheus par insights-service.
CREATE TABLE ingest_offsets (
    topic        TEXT        NOT NULL,
    partition_id INTEGER     NOT NULL CHECK (partition_id >= 0),
    next_offset  BIGINT      NOT NULL CHECK (next_offset >= 0),   -- dernier offset ingéré + 1 (même convention que l'offset de fin Kafka)
    updated_at   TIMESTAMPTZ NOT NULL DEFAULT now(),
    PRIMARY KEY (topic, partition_id)
);
COMMENT ON TABLE ingest_offsets IS 'Prochain offset à ingérer par partition ; monotone (upsert GREATEST) donc idempotent si un lot est rejoué.';
