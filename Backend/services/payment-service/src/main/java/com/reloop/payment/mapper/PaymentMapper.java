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
        return new PaymentResponse(p.id(), p.orderId(), p.amountCents(), p.currency(), p.status(), p.provider(), p.providerReference(),
                attempts.stream().map(a -> new PaymentAttemptResponse(a.attemptNo(), a.status(), a.businessRetry())).toList(),
                "PENDING".equals(p.status()) ? p.checkoutUrl() : null, "PENDING".equals(p.status()) ? p.checkoutExpiresAt() : null);
    }
}
