package com.reloop.payment.mapper;

import java.util.List;

import com.reloop.payment.dto.PaymentAttemptResponse;
import com.reloop.payment.dto.PaymentResponse;
import com.reloop.payment.entity.Payment;
import com.reloop.payment.entity.PaymentAttempt;

/** Entités de persistance -> objets d'API (l'API ne renvoie jamais une entité). */
public final class PaymentMapper {
    private PaymentMapper() {}

    public static PaymentResponse toResponse(Payment p, List<PaymentAttempt> attempts) {
        return new PaymentResponse(p.getId(), p.getOrderId(), p.getAmountCents(), p.getCurrency(), p.getStatus(), p.getProvider(), p.getProviderReference(),
                attempts.stream().map(a -> new PaymentAttemptResponse(a.getAttemptNo(), a.getStatus(), a.isBusinessRetry())).toList(),
                "PENDING".equals(p.getStatus()) ? p.getCheckoutUrl() : null, "PENDING".equals(p.getStatus()) ? p.getCheckoutExpiresAt() : null);
    }
}
