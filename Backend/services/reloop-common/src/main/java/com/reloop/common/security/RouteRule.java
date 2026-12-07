package com.reloop.common.security;

import org.springframework.http.HttpMethod;

/**
 * Règle d'autorisation par route, appliquée dans la chaîne de filtres AVANT la résolution et la validation du corps :
 * un rôle insuffisant reçoit 403 sans jamais apprendre quoi que ce soit sur la validité de sa requête (avec @PreAuthorize seul,
 * la validation s'exécute d'abord et renvoie 422). Les services déclarent leurs règles ; @PreAuthorize reste en défense en profondeur.
 * Le contrôle d'OBJET (un client ne voit que ses commandes) reste dans le code métier.
 */
public record RouteRule(HttpMethod method, String pattern, String... roles) {}
