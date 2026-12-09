package com.reloop.payment.dto;

import java.util.LinkedHashMap;
import java.util.Map;
import com.reloop.common.dto.Link;
import com.reloop.common.dto.Linked;

import java.util.List;
import java.util.UUID;

/** Paiement d'une commande (simulé ou Stripe en mode test), avec l'historique de ses tentatives et, s'il reste à payer chez Stripe, l'adresse de la page de paiement. */
public record PaymentResponse(UUID id, long orderId, long amountCents, String currency, String status, String provider,
                              String providerReference, List<PaymentAttemptResponse> attempts, String checkoutUrl, java.time.Instant checkoutExpiresAt) implements Linked {
    @Override
    public Map<String, Link> links() {
        Map<String, Link> links = new LinkedHashMap<>();
        links.put("self", Link.get("/v1/payments/" + id));
        links.put("order", Link.get("/v1/orders/" + orderId));
        return links;
    }
}
