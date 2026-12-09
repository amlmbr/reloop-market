package com.reloop.common.security;

import org.springframework.http.HttpMethod;

/**
 * Route SANS jeton Bearer, déclarée explicitement par un service : réservée aux appels d'un tiers qui ne peut pas détenir de jeton (webhook d'un fournisseur
 * de paiement). Chaque route publique doit s'authentifier autrement (signature du message) et reste invisible depuis la gateway tant qu'elle n'y est pas routée.
 */
public record PublicRoute(HttpMethod method, String pattern) {}
