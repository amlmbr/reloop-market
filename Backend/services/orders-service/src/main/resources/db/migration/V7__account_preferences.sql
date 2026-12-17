-- Préférences personnelles d'un compte (langue, thème). Clé = identité du jeton (iss, sub) : jamais un identifiant fourni par le client. Aucun rôle ni rattachement n'est modifiable ici.
CREATE TABLE user_preferences (
    auth_issuer  TEXT        NOT NULL,
    auth_subject TEXT        NOT NULL,
    language     TEXT        NOT NULL,
    theme        TEXT        NOT NULL DEFAULT 'system',
    updated_at   TIMESTAMPTZ NOT NULL DEFAULT now(),
    PRIMARY KEY (auth_issuer, auth_subject),
    CONSTRAINT user_preferences_language CHECK (language IN ('fr', 'en')),
    CONSTRAINT user_preferences_theme CHECK (theme IN ('light', 'dark', 'system'))
);
COMMENT ON TABLE user_preferences IS 'Préférences personnelles (distinctes des paramètres de la plateforme). updated_at = date du CHOIX, pour départager appareil et compte.';
GRANT SELECT, INSERT, UPDATE ON user_preferences TO orders_svc;
