-- Schéma assistant (innovations A6 et A9) : mémoire des conversations, tâches asynchrones, appels d'outils, REGISTRE des actions d'interface,
-- basculements de fournisseur d'IA, brouillons d'achat avec approbation liée au contenu.
-- Aucune donnée d'un autre service n'est lue ici : références externes seulement (dossier, produit), vérifiées par API.
-- Aucune chaîne de pensée n'est stockée : seulement les messages utiles, les étapes factuelles et les résultats d'outils (résumés).

CREATE FUNCTION touch_updated_at() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN NEW.updated_at = now(); RETURN NEW; END $$;

CREATE TABLE conversations (
    id          UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    owner_sub   TEXT        NOT NULL CHECK (length(btrim(owner_sub)) > 0),      -- claim sub du jeton Keycloak : une conversation n'est jamais partagée
    title       TEXT        CHECK (title IS NULL OR length(title) <= 200),
    created_at  TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at  TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE INDEX conversations_owner_idx ON conversations (owner_sub, updated_at DESC);
CREATE TRIGGER conversations_touch BEFORE UPDATE ON conversations FOR EACH ROW EXECUTE FUNCTION touch_updated_at();

CREATE TABLE messages (
    id               BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    conversation_id  UUID        NOT NULL REFERENCES conversations (id) ON DELETE CASCADE,
    role             TEXT        NOT NULL CHECK (role IN ('user', 'assistant')),
    content          TEXT        NOT NULL CHECK (length(content) <= 20000),
    provider         TEXT,                                                       -- fournisseur RÉELLEMENT utilisé (azure | local), jamais celui qui était prévu
    model            TEXT,
    task_id          UUID,
    created_at       TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE INDEX messages_conversation_idx ON messages (conversation_id, id);

-- Une demande de l'utilisateur = une tâche asynchrone (le modèle local peut mettre plus de 10 s : la passerelle ne doit pas être bloquée).
CREATE TABLE tasks (
    id               UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    conversation_id  UUID        NOT NULL REFERENCES conversations (id) ON DELETE CASCADE,
    owner_sub        TEXT        NOT NULL,
    state            TEXT        NOT NULL DEFAULT 'queued' CHECK (state IN ('queued', 'running', 'done', 'failed', 'cancelled')),
    steps            JSONB       NOT NULL DEFAULT '[]'::jsonb,                  -- étapes d'exécution FACTUELLES (recherche, consultation, préparation, résultat)
    result           JSONB,
    error            TEXT,
    created_at       TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at       TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE INDEX tasks_conversation_idx ON tasks (conversation_id, created_at);
CREATE TRIGGER tasks_touch BEFORE UPDATE ON tasks FOR EACH ROW EXECUTE FUNCTION touch_updated_at();

CREATE TABLE tool_calls (
    id               BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    task_id          UUID        NOT NULL REFERENCES tasks (id) ON DELETE CASCADE,
    conversation_id  UUID        NOT NULL REFERENCES conversations (id) ON DELETE CASCADE,
    name             TEXT        NOT NULL,
    args             JSONB       NOT NULL DEFAULT '{}'::jsonb,
    status           TEXT        NOT NULL CHECK (status IN ('ok', 'denied', 'error')),
    source           JSONB,                                                      -- API appelée, fetched_at, filtres effectifs
    result_summary   TEXT        CHECK (result_summary IS NULL OR length(result_summary) <= 2000),
    duration_ms      INTEGER,
    created_at       TIMESTAMPTZ NOT NULL DEFAULT now()
);

-- REGISTRE des actions d'interface : le modèle PROPOSE, le serveur AUTORISE, le client ACCUSE. Une même intention n'est jamais enregistrée deux fois.
CREATE TABLE ui_actions (
    action_id        UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    conversation_id  UUID        NOT NULL REFERENCES conversations (id) ON DELETE CASCADE,
    task_id          UUID        REFERENCES tasks (id) ON DELETE SET NULL,
    owner_sub        TEXT        NOT NULL,
    type             TEXT        NOT NULL CHECK (type IN ('navigate', 'apply_filters', 'open_detail', 'prefill_draft', 'highlight_section')),
    route_id         TEXT        NOT NULL,
    params           JSONB       NOT NULL DEFAULT '{}'::jsonb,
    state            TEXT        NOT NULL DEFAULT 'authorized' CHECK (state IN ('proposed', 'authorized', 'sent', 'executed', 'failed', 'cancelled')),
    idempotency_key  TEXT        NOT NULL,
    expires_at       TIMESTAMPTZ NOT NULL,
    created_at       TIMESTAMPTZ NOT NULL DEFAULT now(),
    acked_at         TIMESTAMPTZ,
    ack_detail       TEXT        CHECK (ack_detail IS NULL OR length(ack_detail) <= 500),
    UNIQUE (conversation_id, idempotency_key)
);
CREATE INDEX ui_actions_owner_idx ON ui_actions (owner_sub, created_at DESC);

-- Basculements Azure -> local (et retours) : append-only, conservés même si la conversation est supprimée (pas de clé étrangère).
CREATE TABLE provider_events (
    id               BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    conversation_id  UUID,
    task_id          UUID,
    from_provider    TEXT,
    to_provider      TEXT        NOT NULL,
    cause            TEXT        NOT NULL,
    occurred_at      TIMESTAMPTZ NOT NULL DEFAULT now()
);

-- A9 : brouillons d'achat. L'approbation est liée à la VERSION et au HASH du contenu : toute modification la rend caduque.
-- Les fournisseurs sont SIMULÉS ; aucun envoi, aucun engagement réel n'existe.
CREATE TABLE purchase_proposals (
    id                  UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    created_by          TEXT        NOT NULL,
    status              TEXT        NOT NULL DEFAULT 'DRAFT'
        CHECK (status IN ('DRAFT', 'PENDING_APPROVAL', 'APPROVED', 'REJECTED', 'EXECUTING', 'COMPLETED', 'FAILED', 'EXPIRED')),
    version             INTEGER     NOT NULL DEFAULT 1 CHECK (version >= 1),
    budget_cents        BIGINT      NOT NULL CHECK (budget_cents >= 0),
    plan                JSONB       NOT NULL,                                    -- résultat de A5 (lignes, dossiers, hypothèses) au moment du calcul
    supplier            TEXT        NOT NULL DEFAULT 'SIMULATED' CHECK (supplier = 'SIMULATED'),
    content_hash        TEXT        NOT NULL CHECK (length(content_hash) = 64),
    expires_at          TIMESTAMPTZ NOT NULL,
    approved_by         TEXT,
    approved_at         TIMESTAMPTZ,
    approved_version    INTEGER,
    approved_hash       TEXT,
    decision_note       TEXT        CHECK (decision_note IS NULL OR length(decision_note) <= 500),
    creation_key        TEXT        UNIQUE,                                  -- idempotence de la création (tâche + arguments) : un rejeu ne crée pas un deuxième brouillon
    execution_key       TEXT        UNIQUE,                                      -- clé d'idempotence de l'exécution : un retry ne crée pas un deuxième engagement
    executed_at         TIMESTAMPTZ,
    execution_ref       TEXT,
    source_task_id      UUID,
    created_at          TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at          TIMESTAMPTZ NOT NULL DEFAULT now(),
    CONSTRAINT approved_requires_binding CHECK (status NOT IN ('APPROVED', 'EXECUTING', 'COMPLETED') OR (approved_hash IS NOT NULL AND approved_version IS NOT NULL AND approved_by IS NOT NULL))
);
CREATE INDEX purchase_proposals_status_idx ON purchase_proposals (status, created_at DESC);
CREATE TRIGGER purchase_proposals_touch BEFORE UPDATE ON purchase_proposals FOR EACH ROW EXECUTE FUNCTION touch_updated_at();

CREATE TABLE proposal_events (
    id            BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    proposal_id   UUID        NOT NULL,
    event_type    TEXT        NOT NULL,
    from_status   TEXT,
    to_status     TEXT,
    actor         TEXT        NOT NULL,
    detail        JSONB       NOT NULL DEFAULT '{}'::jsonb,
    occurred_at   TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE INDEX proposal_events_idx ON proposal_events (proposal_id, id);
