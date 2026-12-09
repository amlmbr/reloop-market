-- Phase 2 : assistant client, assistant interne enrichi, rapports, réceptions de stock, automatisations, journal des appels aux modèles, mémoire explicite.
-- Les tables par défaut sont accessibles au rôle assistant_svc par les privilèges par défaut du schéma (voir le bootstrap). Aucune donnée d'un autre service n'est copiée :
-- les quantités de stock restent dans le service Stock (les lignes de réception ne gardent que la demande et son résultat).

-- 1. Public : personnel ou client. Une conversation client n'est jamais lisible par l'assistant du personnel (même identité), et inversement.
ALTER TABLE conversations ADD COLUMN audience TEXT NOT NULL DEFAULT 'staff' CHECK (audience IN ('staff', 'customer'));
CREATE INDEX conversations_audience_idx ON conversations (owner_sub, audience, updated_at DESC);

-- 2. Tâches : états du harnais, corrélation, compteurs de ressources.
ALTER TABLE tasks DROP CONSTRAINT tasks_state_check;
ALTER TABLE tasks ADD CONSTRAINT tasks_state_check CHECK (state IN ('queued', 'running', 'awaiting_approval', 'done', 'partial', 'failed', 'cancelled', 'interrupted'));
ALTER TABLE tasks ADD COLUMN audience TEXT NOT NULL DEFAULT 'staff' CHECK (audience IN ('staff', 'customer'));
ALTER TABLE tasks ADD COLUMN correlation_id TEXT;
ALTER TABLE tasks ADD COLUMN step_count INTEGER NOT NULL DEFAULT 0;
ALTER TABLE tasks ADD COLUMN tokens_in INTEGER NOT NULL DEFAULT 0;
ALTER TABLE tasks ADD COLUMN tokens_out INTEGER NOT NULL DEFAULT 0;
ALTER TABLE tasks ADD COLUMN resume_count INTEGER NOT NULL DEFAULT 0;
ALTER TABLE tasks ADD COLUMN limits JSONB;                                    -- limites appliquées (étapes, durée, jetons) et celles atteintes
CREATE INDEX tasks_state_idx ON tasks (state) WHERE state IN ('queued', 'running', 'awaiting_approval', 'interrupted');

ALTER TABLE tool_calls ADD COLUMN correlation_id TEXT;
ALTER TABLE tool_calls ADD COLUMN idempotency_key TEXT;                      -- clé de l'opération métier lorsqu'il s'agit d'une écriture

-- 3. Journal des appels aux modèles : fournisseur RÉELLEMENT utilisé, raison de bascule, délais, tentatives, jetons, cache. Jamais de secret ni de contenu de message.
CREATE TABLE provider_calls (
    id               BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    task_id          UUID,
    conversation_id  UUID,
    correlation_id   TEXT,
    purpose          TEXT        NOT NULL DEFAULT 'chat',
    provider         TEXT        NOT NULL,
    model            TEXT,
    attempt          INTEGER     NOT NULL DEFAULT 1,
    outcome          TEXT        NOT NULL,                                   -- ok | timeout | rate_limited | unavailable | refused | skipped
    reason           TEXT,                                                    -- cause de bascule ou de saut (jamais un secret)
    latency_ms       INTEGER,
    tokens_in        INTEGER,
    tokens_out       INTEGER,
    cached_tokens    INTEGER,                                                 -- jetons servis par le cache de consigne du fournisseur, si le fournisseur le déclare
    truncated        BOOLEAN     NOT NULL DEFAULT FALSE,
    created_at       TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE INDEX provider_calls_task_idx ON provider_calls (task_id, id);
CREATE INDEX provider_calls_time_idx ON provider_calls (created_at DESC);

-- 4. Mémoire : PRÉFÉRENCES explicitement mémorisées, séparées de l'historique de conversation et supprimables.
CREATE TABLE user_preferences (
    owner_sub   TEXT        NOT NULL,
    audience    TEXT        NOT NULL CHECK (audience IN ('staff', 'customer')),
    key         TEXT        NOT NULL CHECK (key IN ('language', 'report_period', 'report_format', 'detail_level')),
    value       TEXT        NOT NULL CHECK (length(value) <= 80),
    updated_at  TIMESTAMPTZ NOT NULL DEFAULT now(),
    PRIMARY KEY (owner_sub, audience, key)
);

-- 5. Rapports : calcul DÉTERMINISTE ; période, fuseau, filtres, sources, date de génération et données indisponibles sont conservés avec le résultat.
CREATE TABLE reports (
    id             UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    owner_sub      TEXT        NOT NULL,
    kind           TEXT        NOT NULL CHECK (kind IN ('daily', 'weekly', 'on_demand')),
    trigger        TEXT        NOT NULL DEFAULT 'user' CHECK (trigger IN ('user', 'schedule', 'event')),
    period_start   TIMESTAMPTZ NOT NULL,
    period_end     TIMESTAMPTZ NOT NULL,
    timezone       TEXT        NOT NULL,
    filters        JSONB       NOT NULL DEFAULT '{}'::jsonb,
    content        JSONB       NOT NULL,                                      -- sections calculées (chiffres, tableaux)
    sources        JSONB       NOT NULL DEFAULT '[]'::jsonb,                  -- API lues, date de lecture, filtres effectifs
    unavailable    JSONB       NOT NULL DEFAULT '[]'::jsonb,                  -- sections non calculables (service en erreur, droit absent) : jamais un zéro
    correlation_id TEXT,
    generated_at   TIMESTAMPTZ NOT NULL DEFAULT now(),
    UNIQUE (owner_sub, kind, trigger, period_start, period_end, filters)
);
CREATE INDEX reports_owner_idx ON reports (owner_sub, generated_at DESC);

CREATE TABLE report_files (
    report_id   UUID        NOT NULL REFERENCES reports (id) ON DELETE CASCADE,
    format      TEXT        NOT NULL CHECK (format IN ('json', 'csv', 'md', 'xlsx')),
    content     BYTEA       NOT NULL,
    sha256      TEXT        NOT NULL,
    verified    BOOLEAN     NOT NULL DEFAULT FALSE,                          -- relu après génération (XLSX rouvert, CSV relu) : un fichier non relu n'est pas proposé
    verification TEXT,
    created_at  TIMESTAMPTZ NOT NULL DEFAULT now(),
    PRIMARY KEY (report_id, format)
);

-- 6. Réceptions de stock : extraction, validation et exécution sont SÉPARÉES ; chaque ligne a sa clé d'idempotence ; rien n'est remplacé par un total généré.
CREATE TABLE receipt_policy (
    id                       SMALLINT PRIMARY KEY DEFAULT 1 CHECK (id = 1),    -- une seule politique active
    auto_apply_enabled       BOOLEAN     NOT NULL DEFAULT FALSE,               -- désactivé par défaut : aucune application automatique sans décision d'un administrateur
    allowed_roles            TEXT[]      NOT NULL DEFAULT ARRAY['admin']::TEXT[],
    allowed_warehouses       BIGINT[]    NOT NULL DEFAULT ARRAY[]::BIGINT[],   -- vide = aucun entrepôt autorisé
    allowed_formats          TEXT[]      NOT NULL DEFAULT ARRAY['json', 'csv']::TEXT[],
    max_lines                INTEGER     NOT NULL DEFAULT 200 CHECK (max_lines BETWEEN 1 AND 5000),
    max_quantity_per_line    INTEGER     NOT NULL DEFAULT 50 CHECK (max_quantity_per_line BETWEEN 1 AND 100000),
    max_total_quantity       INTEGER     NOT NULL DEFAULT 500 CHECK (max_total_quantity BETWEEN 1 AND 1000000),
    updated_by               TEXT,
    updated_at               TIMESTAMPTZ NOT NULL DEFAULT now()
);
INSERT INTO receipt_policy (id) VALUES (1);

CREATE TABLE receipt_batches (
    id              UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    receipt_ref     TEXT        NOT NULL CHECK (length(btrim(receipt_ref)) BETWEEN 3 AND 80),   -- identifiant du document de réception
    owner_sub       TEXT        NOT NULL,
    source_format   TEXT        NOT NULL CHECK (source_format IN ('json', 'csv', 'xlsx')),
    source_name     TEXT,
    source_sha256   TEXT        NOT NULL,
    state           TEXT        NOT NULL DEFAULT 'extracted' CHECK (state IN ('extracted', 'validated', 'applying', 'applied', 'partial', 'rejected', 'cancelled')),
    mode            TEXT        NOT NULL DEFAULT 'review' CHECK (mode IN ('review', 'auto')),
    policy_snapshot JSONB,                                                     -- politique en vigueur lors du traitement (audit)
    correlation_id  TEXT,
    created_at      TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at      TIMESTAMPTZ NOT NULL DEFAULT now(),
    UNIQUE (receipt_ref)                                                       -- un document de réception ne s'applique qu'une fois
);
CREATE TRIGGER receipt_batches_touch BEFORE UPDATE ON receipt_batches FOR EACH ROW EXECUTE FUNCTION touch_updated_at();

CREATE TABLE receipt_lines (
    id              UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    batch_id        UUID        NOT NULL REFERENCES receipt_batches (id) ON DELETE CASCADE,
    line_no         INTEGER     NOT NULL,
    line_ref        TEXT        NOT NULL,                                      -- identifiant de ligne (fourni, ou numéro de ligne du document)
    raw             JSONB       NOT NULL,                                      -- ce qui a été EXTRAIT, sans interprétation
    normalized      JSONB,                                                     -- ce qui a été VALIDÉ (produit, entrepôt, quantité, série, contrôle)
    status          TEXT        NOT NULL DEFAULT 'extracted' CHECK (status IN ('extracted', 'valid', 'pending', 'rejected', 'duplicate', 'applying', 'applied', 'failed')),
    reason          TEXT,                                                      -- raison précise d'une attente, d'un rejet ou d'un échec
    idempotency_key TEXT        NOT NULL,                                      -- clé envoyée au service Stock ; stable d'un rejeu à l'autre
    effect          JSONB,                                                     -- résultat renvoyé par le service Stock (mouvement ou exemplaire créé)
    applied_by      TEXT,
    applied_at      TIMESTAMPTZ,
    UNIQUE (batch_id, line_ref),
    UNIQUE (idempotency_key)
);
CREATE INDEX receipt_lines_batch_idx ON receipt_lines (batch_id, line_no);

-- 7. Automatisations : exécutions planifiées ou déclenchées par événement, une exécution par fenêtre (idempotentes).
CREATE TABLE automation_runs (
    id            UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    automation    TEXT        NOT NULL CHECK (automation IN ('daily_report', 'weekly_report', 'low_stock_replenishment')),
    window_key    TEXT        NOT NULL,                                       -- ex. 2026-11-24 ou 2026-W48 : une seule exécution par fenêtre
    state         TEXT        NOT NULL DEFAULT 'running' CHECK (state IN ('running', 'done', 'partial', 'failed', 'skipped')),
    detail        JSONB,
    started_at    TIMESTAMPTZ NOT NULL DEFAULT now(),
    finished_at   TIMESTAMPTZ,
    UNIQUE (automation, window_key)
);
