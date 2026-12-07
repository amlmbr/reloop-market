package com.reloop.orders.client;

import java.util.Map;

import org.springframework.http.HttpMethod;
import org.springframework.stereotype.Component;

/** Client de payment-service (paiement simulé). */
@Component
public class PaymentClient {
    private final ResilientHttpClient http;
    private final ServiceTokenProvider tokens;

    public PaymentClient(ResilientHttpClient http, ServiceTokenProvider tokens) {
        this.http = http;
        this.tokens = tokens;
    }

    /** Pas de retry automatique : un timeout laisse le résultat INCONNU, résolu par consultation (byOrder), jamais par un 2e paiement. */
    public DownstreamResponse pay(long orderId, long amountCents, String currency, String idemKey, boolean businessRetry, String simulate, String onBehalfOf) {
        Map<String, String> h = tokens.headers(onBehalfOf, idemKey);
        if (simulate != null) h.put("X-Simulate", simulate);
        return http.call("payment", false, HttpMethod.POST, http.props().paymentUrl() + "/v1/payments", h,
                Map.of("order_id", orderId, "amount_cents", amountCents, "currency", currency, "business_retry", businessRetry));
    }

    public DownstreamResponse paymentByOrder(long orderId) {
        return http.call("payment", true, HttpMethod.GET, http.props().paymentUrl() + "/v1/payments?order_id=" + orderId, tokens.headers(null, null), null);
    }
}
