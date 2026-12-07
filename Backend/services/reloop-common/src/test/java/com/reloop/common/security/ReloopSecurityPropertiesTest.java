package com.reloop.common.security;

import static org.junit.jupiter.api.Assertions.assertEquals;

import org.junit.jupiter.api.Test;

/** Réglages de validation des jetons : l'audience par défaut est celle des API ReLoop ; l'issuer et le JWKS sont obligatoirement fournis par l'environnement. */
class ReloopSecurityPropertiesTest {

    @Test
    void audienceDefaultsToReloopApi() {
        assertEquals("reloop-api", new ReloopSecurityProperties("http://issuer", "http://jwks", null).audience());
        assertEquals("reloop-api", new ReloopSecurityProperties("http://issuer", "http://jwks", " ").audience());
    }

    @Test
    void explicitAudienceIsKept() {
        assertEquals("autre", new ReloopSecurityProperties("http://issuer", "http://jwks", "autre").audience());
    }
}
