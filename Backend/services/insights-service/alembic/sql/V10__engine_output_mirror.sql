-- Trace COMPLÈTE de chaque moteur : `alerts_shadow` garde désormais le dernier résultat de CHAQUE moteur, propriétaire ou non (ADR-034, amendement du 2026-12-13).
--
-- Défaut corrigé. Jusqu'ici le moteur propriétaire n'écrivait que dans `alerts` ; sa copie dans `alerts_shadow` n'était mise à jour que pendant les périodes où il n'était PAS propriétaire.
-- Dès qu'un moteur avait été propriétaire un moment (Flink, depuis le 2026-12-10), sa copie « shadow » vieillissait : chaque clé créée ou modifiée sous sa propriété en était absente
-- ou périmée. Un retour d'urgence vers l'autre moteur (toujours permis) suivi d'un retour vers lui était alors refusé par le garde d'accord (99,9 %) alors que les deux moteurs
-- s'accordaient : le garde mesurait la péremption de la copie, pas un désaccord (mesuré : 22 clés sur 5 753, toutes créées pendant la période de propriété ; 243 sur 5 717 après une passe complète).
--
-- Règle : l'écriture d'un moteur est TOUJOURS tracée dans `alerts_shadow` (clé : moteur + alerte) ; elle ne va en plus dans `alerts` que si le moteur est propriétaire. Rien d'autre ne change :
-- un seul moteur écrit `alerts` (donc un seul incident, un seul e-mail), la valeur de retour reste 'OWNER' / 'SHADOW', la vue de comparaison lit toujours la trace du moteur NON propriétaire.
CREATE OR REPLACE FUNCTION write_alert(p_engine TEXT, p_key TEXT, p_type TEXT, p_severity TEXT, p_subject TEXT, p_message TEXT, p_raised_at TIMESTAMPTZ, p_active BOOLEAN)
RETURNS TEXT LANGUAGE plpgsql AS $$
DECLARE v_owner TEXT; v_engine TEXT := upper(p_engine);
BEGIN
    IF v_engine NOT IN ('SPARK', 'FLINK') THEN
        RAISE EXCEPTION 'moteur inconnu : %', p_engine USING ERRCODE = '22023';
    END IF;
    SELECT owner_engine INTO v_owner FROM alert_rule_engines WHERE alert_type = p_type;
    v_owner := coalesce(v_owner, 'SPARK');

    -- 1. trace du moteur appelant, propriétaire ou non
    IF p_active THEN
        INSERT INTO alerts_shadow (engine, alert_key, alert_type, severity, subject, message, raised_at, last_seen_at, active)
        VALUES (v_engine, p_key, p_type, p_severity, p_subject, p_message, p_raised_at, now(), TRUE)
        ON CONFLICT (engine, alert_key) DO UPDATE SET severity = EXCLUDED.severity, message = EXCLUDED.message, last_seen_at = now(), active = TRUE;
    ELSE
        UPDATE alerts_shadow SET active = FALSE WHERE alerts_shadow.engine = v_engine AND alert_key = p_key AND active;
    END IF;

    -- 2. le propriétaire écrit en plus l'alerte officielle (incidents, e-mails, écran des alertes)
    IF v_owner <> v_engine THEN
        RETURN 'SHADOW';
    END IF;
    IF p_active THEN
        INSERT INTO alerts (alert_key, alert_type, severity, subject, message, raised_at, last_seen_at, active)
        VALUES (p_key, p_type, p_severity, p_subject, p_message, p_raised_at, now(), TRUE)
        ON CONFLICT (alert_key) DO UPDATE SET severity = EXCLUDED.severity, message = EXCLUDED.message, last_seen_at = now(), active = TRUE;
    ELSE
        UPDATE alerts SET active = FALSE WHERE alert_key = p_key AND active;
    END IF;
    RETURN 'OWNER';
END $$;

-- Rattrapage : la trace du moteur actuellement propriétaire reprend l'état de `alerts` (les écritures faites sous sa propriété n'avaient pas été tracées).
-- Les lignes de l'autre moteur ne sont pas touchées : elles sont son résultat réel. Aucune alerte, aucun incident, aucune notification n'est créé ou modifié.
INSERT INTO alerts_shadow (engine, alert_key, alert_type, severity, subject, message, raised_at, first_seen_at, last_seen_at, active)
SELECT e.owner_engine, a.alert_key, a.alert_type, a.severity, a.subject, a.message, a.raised_at, a.last_seen_at, a.last_seen_at, a.active
FROM alerts a JOIN alert_rule_engines e ON e.alert_type = a.alert_type
ON CONFLICT (engine, alert_key) DO UPDATE
    SET severity = EXCLUDED.severity, message = EXCLUDED.message, subject = EXCLUDED.subject, raised_at = EXCLUDED.raised_at,
        last_seen_at = EXCLUDED.last_seen_at, active = EXCLUDED.active;
