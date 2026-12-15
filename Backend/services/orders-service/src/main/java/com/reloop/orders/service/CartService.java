package com.reloop.orders.service;

import java.util.HashSet;
import java.util.List;
import java.util.Set;

import com.reloop.common.exception.ApiException;
import com.reloop.orders.dto.CartActivityRequest;
import com.reloop.orders.dto.OrderLineRequest;
import org.springframework.http.ResponseEntity;
import org.springframework.security.oauth2.jwt.Jwt;

/**
 * Activité du panier (ADR-039) : le front-office signale l'état du panier ; le service écrit l'événement `cart.updated` dans l'outbox (relayé vers Kafka), d'où la règle
 * « panier abandonné » du pipeline. Le client est celui du jeton (jamais un identifiant fourni), aucun prix ni nom n'est conservé, et la requête est idempotente.
 */
public interface CartService {

    /** Enregistre l'activité ; 202 avec le résumé, 403 si aucun client commercial n'est associé au compte. */
    ResponseEntity<String> record(CartActivityRequest in, String key, Jwt jwt);

    public record Summary(int items, long units) {}

    /** Nombre de lignes et d'unités ; un produit ne doit apparaître qu'une fois (même règle que la commande). */
    static Summary summarize(List<OrderLineRequest> lines) {
        Set<Integer> seen = new HashSet<>();
        long units = 0;
        for (OrderLineRequest l : lines) {
            if (!seen.add(l.productId())) throw new ApiException(422, "VALIDATION_ERROR", "un produit ne doit apparaître qu'une fois");
            units += l.quantity();
        }
        return new Summary(lines.size(), units);
    }

}
