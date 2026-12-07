package com.reloop.payment.dto;

import java.util.LinkedHashMap;
import java.util.Map;
import com.reloop.common.dto.Link;
import com.reloop.common.dto.Linked;

import java.util.List;
import java.util.UUID;

/** Paiement simulé d'une commande, avec l'historique de ses tentatives. */
public record PaymentResponse(UUID id, long orderId, long amountCents, String currency, String status, String provider,
                              String providerReference, List<PaymentAttemptResponse> attempts) implements Linked {
    @Override
    public Map<String, Link> links() {
        Map<String, Link> links = new LinkedHashMap<>();
        links.put("self", Link.get("/v1/payments/" + id));
        links.put("order", Link.get("/v1/orders/" + orderId));
        return links;
    }
}
