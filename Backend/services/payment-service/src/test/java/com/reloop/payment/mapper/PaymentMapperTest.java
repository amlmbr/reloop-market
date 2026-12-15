package com.reloop.payment.mapper;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertTrue;

import java.time.OffsetDateTime;
import java.util.List;

import com.reloop.payment.dto.PaymentResponse;
import com.reloop.payment.entity.Payment;
import com.reloop.payment.entity.PaymentAttempt;
import org.junit.jupiter.api.Test;

/** L'API ne renvoie jamais une entité : le mapper assemble le paiement et ses tentatives (aucune donnée de carte n'existe dans le modèle). */
class PaymentMapperTest {

    @Test
    void mapsPaymentAndAttemptsToTheApiObject() {
        Payment p = Payment.pending(42, 12_500, "EUR", "SIMULATED");
        PaymentAttempt first = p.addAttempt(1, "key-1");
        first.complete("DECLINED", null, "SIMULATED_DECLINE", OffsetDateTime.now());
        PaymentAttempt second = p.addAttempt(2, "key-2");
        second.complete("SUCCEEDED", "SIM-AB12CD34", null, OffsetDateTime.now());
        p.recordOutcome("SUCCEEDED", "SIM-AB12CD34");
        PaymentResponse r = PaymentMapper.toResponse(p, p.getAttempts());
        assertEquals(p.getId(), r.id());
        assertEquals(42, r.orderId());
        assertEquals(12_500, r.amountCents());
        assertEquals("SUCCEEDED", r.status());
        assertEquals(2, r.attempts().size());
        assertTrue(r.attempts().get(1).isBusinessRetry());
        assertEquals("DECLINED", r.attempts().get(0).status());
    }

    @Test
    void noAttemptGivesAnEmptyList() {
        Payment p = Payment.pending(1, 100, "EUR", "SIMULATED");
        assertTrue(PaymentMapper.toResponse(p, List.of()).attempts().isEmpty());
    }
}
