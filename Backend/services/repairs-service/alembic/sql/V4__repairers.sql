-- Réparateurs partenaires (B2B) et suivi de leur intervention (ADR-044).
-- ReLoop vend des pièces ET fait réparer par des partenaires : chaque réparateur déclare ses secteurs (automobile, aéronautique, ferroviaire…), les catégories d'équipement qu'il traite,
-- sa disponibilité et sa charge maximale. Le personnel rapproche un dossier de réparation d'un réparateur disponible, le contacte, puis suit l'intervention jusqu'à la fin.
CREATE TABLE repairers (
    id             UUID        PRIMARY KEY,
    name           TEXT        NOT NULL CHECK (length(btrim(name)) BETWEEN 2 AND 120),
    contact_name   TEXT        CHECK (contact_name IS NULL OR length(contact_name) <= 120),
    email          TEXT        CHECK (email IS NULL OR (length(email) <= 200 AND email ~ '^[^@[:space:]]+@[^@[:space:]]+\.[^@[:space:]]+$')),
    phone          TEXT        CHECK (phone IS NULL OR length(phone) <= 40),
    city           TEXT        CHECK (city IS NULL OR length(city) <= 80),
    country        TEXT        NOT NULL DEFAULT 'FR' CHECK (country ~ '^[A-Z]{2}$'),
    sectors        TEXT[]      NOT NULL CHECK (cardinality(sectors) BETWEEN 1 AND 8),
    categories     TEXT[]      NOT NULL DEFAULT '{}' CHECK (categories <@ ARRAY['PUMP','ELECTRONIC_BOARD','MOTOR','SENSOR','ACCESSORY']::text[]),
    specialties    TEXT        CHECK (specialties IS NULL OR length(specialties) <= 400),
    certifications TEXT        CHECK (certifications IS NULL OR length(certifications) <= 300),
    availability   TEXT        NOT NULL DEFAULT 'AVAILABLE' CHECK (availability IN ('AVAILABLE', 'LIMITED', 'UNAVAILABLE')),
    max_open_jobs  INTEGER     NOT NULL DEFAULT 5 CHECK (max_open_jobs BETWEEN 1 AND 100),
    active         BOOLEAN     NOT NULL DEFAULT TRUE,
    synthetic      BOOLEAN     NOT NULL DEFAULT FALSE,
    version        BIGINT      NOT NULL DEFAULT 0,
    created_at     TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at     TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE UNIQUE INDEX repairers_name_idx ON repairers (lower(name));
CREATE INDEX repairers_search_idx ON repairers (active, availability);

-- Une intervention d'un réparateur sur un dossier. Un seul réparateur actif par dossier (contacté, accepté ou en cours) ; un refus ou une annulation libère le dossier.
CREATE TABLE repair_assignments (
    id                 UUID        PRIMARY KEY,
    request_id         UUID        NOT NULL REFERENCES repair_requests (id),
    repairer_id        UUID        NOT NULL REFERENCES repairers (id),
    status             TEXT        NOT NULL CHECK (status IN ('CONTACTED', 'ACCEPTED', 'IN_PROGRESS', 'COMPLETED', 'DECLINED', 'CANCELLED')),
    note               TEXT        CHECK (note IS NULL OR length(note) <= 500),
    created_by         TEXT        NOT NULL CHECK (length(btrim(created_by)) > 0),
    repairer_notified  BOOLEAN     NOT NULL DEFAULT FALSE,
    created_at         TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at         TIMESTAMPTZ NOT NULL DEFAULT now(),
    CONSTRAINT assignment_completed_ts CHECK (status <> 'COMPLETED' OR updated_at IS NOT NULL)
);
CREATE UNIQUE INDEX repair_assignments_one_active_idx ON repair_assignments (request_id) WHERE status IN ('CONTACTED', 'ACCEPTED', 'IN_PROGRESS');
CREATE INDEX repair_assignments_repairer_idx ON repair_assignments (repairer_id, status);
CREATE INDEX repair_assignments_request_idx ON repair_assignments (request_id, created_at);

-- Secteur de l'équipement à réparer (référentiel du catalogue : AUTOMOTIVE, AERONAUTICS, INDUSTRIAL, RAIL…) : sert au rapprochement avec les réparateurs.
ALTER TABLE repair_requests ADD COLUMN sector TEXT CHECK (sector IS NULL OR sector ~ '^[A-Z][A-Z0-9_]{1,39}$');
