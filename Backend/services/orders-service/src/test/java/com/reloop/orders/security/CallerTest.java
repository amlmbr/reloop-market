package com.reloop.orders.security;

import static org.junit.jupiter.api.Assertions.assertFalse;
import static org.junit.jupiter.api.Assertions.assertTrue;

import java.util.List;

import org.junit.jupiter.api.Test;
import org.springframework.security.oauth2.jwt.Jwt;

/** Le personnel voit toutes les commandes, un client professionnel seulement les siennes : la distinction vient des rôles du jeton validé. */
class CallerTest {

    private static Jwt token(List<String> roles) {
        Jwt.Builder b = Jwt.withTokenValue("t").header("alg", "RS256").subject("u1");
        if (roles != null) b.claim("roles", roles);
        else b.claim("azp", "web");
        return b.build();
    }

    @Test
    void hasRoleReadsTheRolesClaim() {
        assertTrue(Caller.hasRole(token(List.of("sales", "customer")), "sales"));
        assertFalse(Caller.hasRole(token(List.of("customer")), "admin"));
        assertFalse(Caller.hasRole(token(null), "admin"));
    }

    @Test
    void staffIsEveryInternalRoleButNotCustomer() {
        for (String r : List.of("admin", "sales", "analyst", "logistics", "service_account")) {
            assertTrue(Caller.isStaff(token(List.of(r))), r);
        }
        assertFalse(Caller.isStaff(token(List.of("customer"))));
        assertFalse(Caller.isStaff(token(List.of("catalog_manager"))));
    }
}
