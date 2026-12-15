package com.reloop.orders.service;

import java.util.HashSet;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;
import java.util.Set;

import com.reloop.common.event.OutboxWriter;
import com.reloop.common.exception.ApiException;
import com.reloop.common.service.IdempotencyService;
import com.reloop.orders.dto.CartActivityRequest;
import com.reloop.orders.dto.OrderLineRequest;
import com.reloop.orders.repository.CustomerRepository;
import lombok.RequiredArgsConstructor;
import org.springframework.http.ResponseEntity;
import org.springframework.security.oauth2.jwt.Jwt;
import org.springframework.stereotype.Service;

/**
 * Activité du panier (ADR-039) : le front-office signale l'état du panier ; le service écrit l'événement `cart.updated` dans l'outbox (relayé vers Kafka),
 * d'où la règle « panier abandonné » du pipeline. Le client est celui du jeton (jamais un identifiant fourni), aucun prix ni nom n'est conservé, et la requête est
 * idempotente (même clé = même réponse, un seul événement).
 */
@Service
@RequiredArgsConstructor
public class CartServiceImpl implements CartService {
    static final String SCOPE = "cart-activity";

    private final IdempotencyService idem;
    private final OutboxWriter outbox;
    private final CustomerRepository customers;

    @Override
    public ResponseEntity<String> record(CartActivityRequest in, String key, Jwt jwt) {
        long customerId = customers.findLinkedCustomerId(jwt.getIssuer().toString(), jwt.getSubject())
                .orElseThrow(() -> new ApiException(403, "CUSTOMER_NOT_LINKED", "aucun client commercial n'est associé à ce compte"));
        Summary summary = CartService.summarize(in.items());
        return idem.execute(SCOPE, jwt.getSubject(), key, in, () -> {
            Map<String, Object> payload = new LinkedHashMap<>();
            payload.put("customer_id", customerId);
            payload.put("items_count", summary.items());
            payload.put("units", summary.units());
            outbox.write("cart.updated", "cart", "cart:" + customerId, payload);
            Map<String, Object> body = new LinkedHashMap<>();
            body.put("items_count", summary.items());
            body.put("units", summary.units());
            return new IdempotencyService.Result<>(202, body);
        });
    }
}
