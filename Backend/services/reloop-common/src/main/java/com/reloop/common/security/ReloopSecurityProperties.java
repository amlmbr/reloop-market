package com.reloop.common.security;

import org.springframework.boot.context.properties.ConfigurationProperties;

/**
 * issuer : URL PUBLIQUE de Keycloak (valeur du claim iss ; la validation d'issuer n'est jamais désactivée).
 * jwksUri : adresse où récupérer les clés publiques (peut être interne au réseau Compose).
 */
@ConfigurationProperties("reloop.security")
public record ReloopSecurityProperties(String issuer, String jwksUri, String audience) {
    public ReloopSecurityProperties {
        if (audience == null || audience.isBlank()) audience = "reloop-api";
    }
}
