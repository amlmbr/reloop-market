package com.reloop.payment.mapper;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertTrue;

import java.util.List;
import java.util.UUID;

import com.reloop.payment.dto.PaymentResponse;
import com.reloop.payment.entity.Payment;
import com.reloop.payment.entity.PaymentAttempt;
import org.junit.jupiter.api.Test;

/** L'API ne renvoie jamais une entité : le mapper assemble le paiement et ses tentatives (aucune donnée de carte n'existe dans le modèle). */
class PaymentMapperTest {

    @Test
    void mapsPaymentAndAttemptsToTheApiObject() {
        UUID id = UUID.randomUUID();
        Payment p = new Payment(id, 42, 12_500, "EUR", "SUCCEEDED", "SIMULATED", "SIM-AB12CD34", null, null, null);
        PaymentResponse r = PaymentMapper.toResponse(p, List.of(new PaymentAttempt(1, "DECLINED", false), new PaymentAttempt(2, "SUCCEEDED", true)));
        assertEquals(id, r.id());
        assertEquals(42, r.orderId());
        assertEquals(12_500, r.amountCents());
        assertEquals("SUCCEEDED", r.status());
        assertEquals(2, r.attempts().size());
        assertTrue(r.attempts().get(1).isBusinessRetry());
    }

    @Test
    void noAttemptGivesAnEmptyList() {
        Payment p = new Payment(UUID.randomUUID(), 1, 100, "EUR", "PENDING", "SIMULATED", null, null, null, null);
        assertTrue(PaymentMapper.toResponse(p, List.of()).attempts().isEmpty());
    }
}
