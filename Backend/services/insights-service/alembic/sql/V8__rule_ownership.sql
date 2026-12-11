-- Propriétaire EXPLICITE de chaque règle d'alerte (ADR-034, amendement) : une équipe responsable, les moteurs ÉLIGIBLES (ceux qui produisent réellement la règle, vérifiés par des tests),
-- le moteur de repli (retour arrière toujours permis) et la décision (qui, quand, pourquoi). Sans ligne ici, une règle ne peut changer de moteur : pas de propriétaire implicite.
-- La bascule vers un moteur autre que le repli exige en plus un accord d'au moins 99,9 % des clés entre le moteur propriétaire et le moteur en shadow (vue alert_engine_comparison).
CREATE TABLE alert_rule_ownership (
    alert_type       TEXT        PRIMARY KEY REFERENCES alert_rule_engines (alert_type),
    responsible_team TEXT        NOT NULL CHECK (responsible_team IN ('logistics', 'admin', 'catalog_manager', 'analyst', 'sales')),
    eligible_engines TEXT[]      NOT NULL CHECK (cardinality(eligible_engines) >= 1 AND eligible_engines <@ ARRAY['SPARK', 'FLINK']),
    fallback_engine  TEXT        NOT NULL CHECK (fallback_engine IN ('SPARK', 'FLINK')),
    rationale        TEXT        NOT NULL CHECK (btrim(rationale) <> ''),
    decided_by       TEXT        NOT NULL CHECK (btrim(decided_by) <> ''),
    decided_at       TIMESTAMPTZ NOT NULL DEFAULT now(),
    CHECK (fallback_engine = ANY (eligible_engines))
);
INSERT INTO alert_rule_ownership (alert_type, responsible_team, eligible_engines, fallback_engine, rationale, decided_by) VALUES
 ('LOW_STOCK',            'logistics', ARRAY['SPARK', 'FLINK'], 'SPARK', 'Règle à état par clé : portée par Spark et par Flink (accord mesuré, résultat égal à un recalcul indépendant). Spark reste moteur de repli : il continue d''écrire en shadow, le retour arrière est immédiat.', 'responsable données (ADR-034)'),
 ('WAREHOUSE_SATURATION', 'logistics', ARRAY['SPARK'],          'SPARK', 'Règle sur l''état le plus récent de l''entrepôt (ADR-036) : portée par Spark seulement, aucune implémentation Flink.',                                                                                         'responsable données (ADR-036)'),
 ('PAYMENT_FAILURE',      'admin',     ARRAY['SPARK'],          'SPARK', 'Règle sur fenêtre d''une minute : portée par Spark seulement, aucune implémentation Flink.',                                                                                                                   'responsable données (ADR-034)'),
 ('ORDER_SPIKE',          'sales',     ARRAY['SPARK'],          'SPARK', 'Règle sur fenêtre d''une minute : portée par Spark seulement, aucune implémentation Flink.',                                                                                                                   'responsable données (ADR-034)');
UPDATE alert_rule_engines SET reason = 'Spark propriétaire : capacité et occupation publiées dans les événements de stock (ADR-036)' WHERE alert_type = 'WAREHOUSE_SATURATION' AND changed_by = 'migration';

-- Lecture seule pour tous (aucun moteur ne se désigne propriétaire) ; les droits par défaut du schéma donnaient écriture au rôle des moteurs : retirés explicitement.
REVOKE INSERT, UPDATE, DELETE, TRUNCATE ON alert_rule_ownership FROM analytics_writer;
GRANT SELECT ON alert_rule_ownership TO analytics_writer, insights_svc;

-- Bascule : propriétaire explicite, moteur éligible, accord des moteurs (sauf retour au repli). Réservée au propriétaire du schéma.
CREATE OR REPLACE FUNCTION set_alert_rule_engine(p_type TEXT, p_engine TEXT, p_actor TEXT, p_reason TEXT) RETURNS VOID LANGUAGE plpgsql AS $$
DECLARE previous TEXT; own alert_rule_ownership%ROWTYPE; total BIGINT; apart BIGINT;
BEGIN
    IF coalesce(btrim(p_reason), '') = '' OR coalesce(btrim(p_actor), '') = '' THEN
        RAISE EXCEPTION 'acteur et motif obligatoires' USING ERRCODE = '22023';
    END IF;
    SELECT owner_engine INTO previous FROM alert_rule_engines WHERE alert_type = p_type FOR UPDATE;
    IF previous IS NULL THEN RAISE EXCEPTION 'type d''alerte inconnu : %', p_type USING ERRCODE = '22023'; END IF;
    IF upper(p_engine) NOT IN ('SPARK', 'FLINK') THEN RAISE EXCEPTION 'moteur inconnu : %', p_engine USING ERRCODE = '22023'; END IF;
    IF previous = upper(p_engine) THEN RETURN; END IF;
    SELECT * INTO own FROM alert_rule_ownership WHERE alert_type = p_type;
    IF NOT FOUND THEN RAISE EXCEPTION 'propriétaire explicite manquant pour la règle %', p_type USING ERRCODE = '22023'; END IF;
    IF NOT upper(p_engine) = ANY (own.eligible_engines) THEN
        RAISE EXCEPTION 'moteur non éligible pour la règle % : %', p_type, p_engine USING ERRCODE = '22023';
    END IF;
    IF upper(p_engine) <> own.fallback_engine THEN                       -- le retour au moteur de repli n'est jamais bloqué ; toute autre bascule exige l'accord des deux moteurs
        SELECT count(*), count(*) FILTER (WHERE agreement <> 'MATCH') INTO total, apart FROM alert_engine_comparison WHERE alert_type = p_type;
        IF total = 0 THEN RAISE EXCEPTION 'aucune donnée de comparaison pour la règle % : le moteur en shadow n''a rien produit', p_type USING ERRCODE = '22023'; END IF;
        IF apart * 1000 > total THEN
            RAISE EXCEPTION 'accord insuffisant pour la règle % : % clés sur % en désaccord (seuil 0,1 %%)', p_type, apart, total USING ERRCODE = '22023';
        END IF;
    END IF;
    UPDATE alert_rule_engines SET owner_engine = upper(p_engine), changed_at = now(), changed_by = p_actor, reason = p_reason WHERE alert_type = p_type;
    INSERT INTO alert_rule_engine_changes (alert_type, from_engine, to_engine, changed_by, reason) VALUES (p_type, previous, upper(p_engine), p_actor, p_reason);
END $$;
