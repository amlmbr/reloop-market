package com.reloop.orders.security;

import java.util.List;

import org.springframework.security.oauth2.jwt.Jwt;

/** Identité de l'appelant lue dans le jeton déjà validé (rôles du claim `roles`) : jamais dans un en-tête fourni par le client. */
public final class Caller {
    private Caller() {}

    public static boolean hasRole(Jwt jwt, String role) {
        List<String> roles = jwt.getClaimAsStringList("roles");
        return roles != null && roles.contains(role);
    }

    public static boolean isCourier(Jwt jwt) {
        return hasRole(jwt, "courier");
    }

    /** Logistique ou administration : peut agir sur n'importe quelle livraison (affectation, retours). */
    public static boolean isLogistics(Jwt jwt) {
        return hasRole(jwt, "admin") || hasRole(jwt, "logistics");
    }

    /** Personnel de ReLoop (par opposition à un client professionnel) : peut voir toutes les commandes. */
    public static boolean isStaff(Jwt jwt) {
        return hasRole(jwt, "admin") || hasRole(jwt, "sales") || hasRole(jwt, "analyst") || hasRole(jwt, "logistics") || hasRole(jwt, "service_account");
    }
}
