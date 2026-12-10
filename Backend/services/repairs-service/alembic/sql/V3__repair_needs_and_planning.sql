-- Besoin complété (ADR-032) : quantité, urgence, échéance, documents (références, pas de fichier) ; couverture PAR BESOIN (pièce principale + pièces complémentaires) ;
-- une proposition peut réserver plusieurs exemplaires (quantité) et couvre un besoin précis.
ALTER TABLE repair_requests
    ADD COLUMN quantity  INTEGER NOT NULL DEFAULT 1 CHECK (quantity BETWEEN 1 AND 20),
    ADD COLUMN urgency   TEXT    NOT NULL DEFAULT 'NORMAL' CHECK (urgency IN ('LOW','NORMAL','HIGH','CRITICAL')),
    ADD COLUMN due_date  DATE,
    ADD COLUMN documents JSONB   NOT NULL DEFAULT '[]'::jsonb CHECK (jsonb_typeof(documents) = 'array' AND jsonb_array_length(documents) <= 5);
CREATE INDEX repair_requests_priority_idx ON repair_requests (urgency, due_date, created_at);

ALTER TABLE repair_proposals
    ADD COLUMN need_category TEXT CHECK (need_category IS NULL OR need_category IN ('PUMP','ELECTRONIC_BOARD','MOTOR','SENSOR','ACCESSORY')),
    ADD COLUMN unit_ids      UUID[];
UPDATE repair_proposals p SET need_category = r.category, unit_ids = ARRAY[p.unit_id] FROM repair_requests r WHERE r.id = p.request_id;

-- Une seule proposition acceptée PAR BESOIN (avant : une seule par demande). Le même exemplaire ne peut être réservé que par le service Stock (une réservation active par exemplaire).
DROP INDEX repair_proposals_one_accepted_idx;
CREATE UNIQUE INDEX repair_proposals_one_accepted_per_need_idx ON repair_proposals (request_id, coalesce(need_category, '*')) WHERE status = 'ACCEPTED';
