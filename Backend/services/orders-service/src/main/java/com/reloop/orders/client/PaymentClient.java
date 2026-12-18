package com.reloop.orders.client;

import java.util.Map;
import java.util.UUID;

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

    /** Un timeout laisse le résultat INCONNU, résolu par consultation (byOrder), jamais par un 2e paiement. Seule une connexion coupée avant toute réponse est rejouée une fois, avec la même Idempotency-Key. */
    public DownstreamResponse pay(long orderId, long amountCents, String currency, String idemKey, boolean businessRetry, String simulate, String onBehalfOf) {
        Map<String, String> h = tokens.headers(onBehalfOf, idemKey);
        if (simulate != null) h.put("X-Simulate", simulate);
        return http.callIdempotent("payment", HttpMethod.POST, http.props().paymentUrl() + "/v1/payments", h,
                Map.of("order_id", orderId, "amount_cents", amountCents, "currency", currency, "business_retry", businessRetry));
    }

    /** Remboursement simulé, avec une clé déterministe : rejouable sans second remboursement. Un timeout laisse l'étape à reprendre (même clé). */
    public DownstreamResponse refund(UUID paymentId, String idemKey, String reason) {
        return http.callIdempotent("payment", HttpMethod.POST, http.props().paymentUrl() + "/v1/payments/" + paymentId + "/refund", tokens.headers(null, idemKey),
                Map.of("reason", reason));
    }

    /** Page de paiement hébergée par le fournisseur (Stripe, mode test) pour un paiement en attente. Rejouable : une session encore valable est renvoyée. */
    public DownstreamResponse checkoutSession(UUID paymentId, String platform) {
        return http.call("payment", false, HttpMethod.POST, http.props().paymentUrl() + "/v1/payments/" + paymentId + "/checkout-session", tokens.headers(null, null),
                Map.of("platform", platform));
    }

    public DownstreamResponse paymentByOrder(long orderId) {
        return http.call("payment", true, HttpMethod.GET, http.props().paymentUrl() + "/v1/payments?order_id=" + orderId, tokens.headers(null, null), null);
    }
}
