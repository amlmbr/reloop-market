package com.reloop.payment.persistence;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertNotNull;
import static org.junit.jupiter.api.Assertions.assertNull;
import static org.junit.jupiter.api.Assertions.assertThrows;
import static org.junit.jupiter.api.Assertions.assertTrue;

import java.time.OffsetDateTime;
import java.util.ArrayList;
import java.util.List;
import java.util.UUID;
import java.util.concurrent.Callable;
import java.util.concurrent.CountDownLatch;
import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;
import java.util.concurrent.Future;

import com.reloop.common.exception.ApiException;
import com.reloop.payment.PaymentApplication;
import com.reloop.payment.dto.CreatePaymentRequest;
import com.reloop.payment.dto.PaymentResponse;
import com.reloop.payment.service.PaymentService;
import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.api.condition.EnabledIfEnvironmentVariable;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.boot.test.context.SpringBootTest;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.test.context.DynamicPropertyRegistry;
import org.springframework.test.context.DynamicPropertySource;

/**
 * payment-service au complet (contexte Spring réel, mappage VALIDÉ contre le schéma réel produit par Flyway, rôle payments_svc) : un paiement par commande,
 * tentatives, refus puis nouvelle tentative explicite, résultat inconnu, remboursement rejouable, événements d'outbox, et deux demandes simultanées pour la
 * même commande (jamais deux paiements). Aucun paiement réel : fournisseur simulé.
 */
@SpringBootTest(classes = PaymentApplication.class, properties = {
        "spring.jpa.hibernate.ddl-auto=validate", "reloop.payments.simulation-enabled=true", "reloop.payments.provider=simulated",
        "reloop.payments.decline-above-cents=2000000"})
@EnabledIfEnvironmentVariable(named = SandboxDatabase.URL_VARIABLE, matches = ".+")
class PaymentServiceIntegrationTest {
    @DynamicPropertySource
    static void database(DynamicPropertyRegistry registry) {
        SandboxDatabase.register(registry);
    }

    @Autowired PaymentService service;
    @Autowired JdbcTemplate jdbc;

    private static long nextOrder = 9_000_000L + (System.nanoTime() % 100_000L);

    @BeforeEach
    void clean() {
        jdbc.update("DELETE FROM outbox_events");
        jdbc.update("DELETE FROM idempotency_keys");
    }

    private static synchronized long order() {
        return ++nextOrder;
    }

    private static CreatePaymentRequest request(long orderId, long cents, Boolean retry) {
        return new CreatePaymentRequest(orderId, cents, "EUR", retry);
    }

    private List<String> events(long orderId) {
        return jdbc.queryForList("SELECT event_type FROM outbox_events WHERE payload->>'order_id' = ? ORDER BY occurred_at, event_id", String.class, String.valueOf(orderId));
    }

    @Test
    void simulatedPaymentSucceedsAndWritesItsEventInTheSameTransaction() {
        long o = order();
        PaymentResponse r = service.create(request(o, 12_500, null), "key-" + o, null);
        assertEquals("SUCCEEDED", r.status());
        assertEquals("SIMULATED", r.provider());
        assertTrue(r.providerReference().startsWith("SIM-"));
        assertEquals(1, r.attempts().size());
        assertEquals("SUCCEEDED", r.attempts().get(0).status());
        assertEquals(List.of("payment.succeeded"), events(o));
        var row = jdbc.queryForMap("SELECT p.status, p.version, p.currency, a.completed_at, a.idem_key, a.is_business_retry, p.updated_at > p.created_at AS touched "
                + "FROM payments p JOIN payment_attempts a ON a.payment_id = p.id WHERE p.order_id = ?", o);
        assertEquals("SUCCEEDED", row.get("status"));
        assertEquals("EUR", row.get("currency"));
        assertNotNull(row.get("completed_at"));
        assertEquals("key-" + o, row.get("idem_key"));
        assertEquals(false, row.get("is_business_retry"));
        assertTrue((Long) row.get("version") >= 1L, "la version s'incrémente à chaque écriture");
    }

    @Test
    void secondPaymentForTheSameOrderIsRefusedOrMismatched() {
        long o = order();
        service.create(request(o, 5_000, null), "k1-" + o, null);
        assertEquals("ALREADY_PAID", assertThrows(ApiException.class, () -> service.create(request(o, 5_000, null), "k2-" + o, null)).code());
        assertEquals("PAYMENT_AMOUNT_MISMATCH", assertThrows(ApiException.class, () -> service.create(request(o, 6_000, null), "k3-" + o, null)).code());
        assertEquals(1, jdbc.queryForObject("SELECT count(*) FROM payments WHERE order_id = ?", Integer.class, o));
    }

    @Test
    void declinedPaymentNeedsAnExplicitBusinessRetry() {
        long o = order();
        PaymentResponse declined = service.create(request(o, 7_000, null), "d1-" + o, "decline");
        assertEquals("DECLINED", declined.status());
        assertEquals(List.of("payment.declined"), events(o));
        assertEquals("PAYMENT_ALREADY_DECLINED", assertThrows(ApiException.class, () -> service.create(request(o, 7_000, null), "d2-" + o, null)).code());
        PaymentResponse ok = service.create(request(o, 7_000, true), "d3-" + o, null);
        assertEquals("SUCCEEDED", ok.status());
        assertEquals(2, ok.attempts().size());
        assertTrue(ok.attempts().get(1).isBusinessRetry());
        assertEquals("DECLINED", ok.attempts().get(0).status());
        assertEquals(List.of("payment.declined", "payment.succeeded"), events(o));
        assertEquals(1, jdbc.queryForObject("SELECT count(*) FROM payment_attempts a JOIN payments p ON p.id = a.payment_id WHERE p.order_id = ? AND a.status = 'SUCCEEDED'", Integer.class, o));
    }

    @Test
    void amountAboveTheSimulatedLimitIsDeclined() {
        long o = order();
        PaymentResponse r = service.create(request(o, 2_000_001, null), "big-" + o, null);
        assertEquals("DECLINED", r.status());
        assertEquals("AMOUNT_LIMIT_SIMULATED", jdbc.queryForObject("SELECT decline_reason FROM payment_attempts a JOIN payments p ON p.id = a.payment_id WHERE p.order_id = ?", String.class, o));
    }

    @Test
    void lostAnswerIsUnknownThenResolvedByConsultation() {
        long o = order();
        PaymentResponse unknown = service.create(request(o, 3_000, null), "u1-" + o, "unknown");
        assertEquals("UNKNOWN", unknown.status());
        assertNull(jdbc.queryForObject("SELECT completed_at FROM payment_attempts a JOIN payments p ON p.id = a.payment_id WHERE p.order_id = ?", java.time.OffsetDateTime.class, o));
        assertEquals("PAYMENT_IN_PROGRESS", assertThrows(ApiException.class, () -> service.create(request(o, 3_000, null), "u2-" + o, null)).code());
        PaymentResponse resolved = service.byOrder(o).orElseThrow();
        assertEquals("SUCCEEDED", resolved.status());
        assertEquals(List.of("payment.succeeded"), events(o));
        assertEquals("SUCCEEDED", service.byId(resolved.id()).status());     // consulter à nouveau ne rejoue rien
        assertEquals(List.of("payment.succeeded"), events(o));
    }

    @Test
    void refundIsReplayableAndOnlyForSucceededPayments() {
        long o = order();
        PaymentResponse paid = service.create(request(o, 4_000, null), "r1-" + o, null);
        PaymentResponse refunded = service.refund(paid.id(), "ORDER_CANCELLED");
        assertEquals("REFUNDED", refunded.status());
        assertEquals(List.of("payment.succeeded", "payment.refunded"), events(o));
        PaymentResponse again = service.refund(paid.id(), "ORDER_CANCELLED");
        assertEquals("REFUNDED", again.status());
        assertEquals(List.of("payment.succeeded", "payment.refunded"), events(o));    // un seul remboursement
        assertEquals("ALREADY_REFUNDED", assertThrows(ApiException.class, () -> service.create(request(o, 4_000, null), "r2-" + o, null)).code());
        var row = jdbc.queryForMap("SELECT refunded_at, refund_reference, refund_reason FROM payments WHERE order_id = ?", o);
        assertNotNull(row.get("refunded_at"));
        assertTrue(row.get("refund_reference").toString().startsWith("SIM-REFUND-"));
        assertEquals("ORDER_CANCELLED", row.get("refund_reason"));

        long declinedOrder = order();
        PaymentResponse declined = service.create(request(declinedOrder, 1_000, null), "r3-" + declinedOrder, "decline");
        assertEquals("NOT_REFUNDABLE", assertThrows(ApiException.class, () -> service.refund(declined.id(), "X")).code());
        assertEquals("NOT_FOUND", assertThrows(ApiException.class, () -> service.refund(UUID.randomUUID(), "X")).code());
        assertEquals("NOT_FOUND", assertThrows(ApiException.class, () -> service.byId(UUID.randomUUID())).code());
        assertTrue(service.byOrder(order()).isEmpty());
    }

    @Test
    void checkoutSessionIsRefusedForTheSimulatedProvider() {
        long o = order();
        PaymentResponse paid = service.create(request(o, 4_000, null), "c1-" + o, null);
        assertEquals("NO_CHECKOUT", assertThrows(ApiException.class, () -> service.checkoutSession(paid.id(), "web")).code());
    }

    @Test
    void simultaneousRequestsForTheSameOrderCreateOnePaymentAndOneSuccess() throws Exception {
        long o = order();
        int callers = 6;
        ExecutorService pool = Executors.newFixedThreadPool(callers);
        CountDownLatch start = new CountDownLatch(1);
        List<Future<String>> results = new ArrayList<>();
        for (int i = 0; i < callers; i++) {
            final int n = i;
            Callable<String> call = () -> {
                start.await();
                try {
                    return service.create(request(o, 9_900, null), "p" + n + "-" + o, null).status();
                } catch (ApiException e) {
                    return e.code();
                }
            };
            results.add(pool.submit(call));
        }
        start.countDown();
        List<String> outcomes = new ArrayList<>();
        for (Future<String> f : results) outcomes.add(f.get());
        pool.shutdown();
        assertEquals(1, outcomes.stream().filter("SUCCEEDED"::equals).count(), outcomes.toString());
        assertTrue(outcomes.stream().allMatch(s -> s.equals("SUCCEEDED") || s.equals("PAYMENT_IN_PROGRESS") || s.equals("ALREADY_PAID")), outcomes.toString());
        assertEquals(1, jdbc.queryForObject("SELECT count(*) FROM payments WHERE order_id = ?", Integer.class, o));
        assertEquals(1, jdbc.queryForObject("SELECT count(*) FROM payment_attempts a JOIN payments p ON p.id = a.payment_id WHERE p.order_id = ?", Integer.class, o));
        assertEquals(List.of("payment.succeeded"), events(o));
    }

    /**
     * Les horodatages d'un changement d'état viennent de l'horloge de la BASE (now() = début de la transaction), la même que created_at, updated_at et requested_at :
     * une seule horloge pour toutes les instances du service, aucun décalage possible entre l'application et la base. Preuve sans décalage à fabriquer : dans une même
     * transaction, completed_at et refunded_at sont EXACTEMENT égaux aux colonnes que la base remplit elle-même (requested_at, updated_at) ; une horloge applicative,
     * même juste, donnerait quelques microsecondes de plus.
     */
    @Test
    void statusTimestampsComeFromTheDatabaseClock() {
        long o = order();
        PaymentResponse paid = service.create(request(o, 4_500, null), "clk-" + o, null);
        var attempt = jdbc.queryForMap("SELECT requested_at, completed_at FROM payment_attempts a JOIN payments p ON p.id = a.payment_id WHERE p.order_id = ?", o);
        assertNotNull(attempt.get("completed_at"));
        assertEquals(attempt.get("requested_at"), attempt.get("completed_at"), "completed_at doit être le now() de la transaction, comme requested_at");
        service.refund(paid.id(), "ORDER_CANCELLED");
        var refunded = jdbc.queryForMap("SELECT refunded_at, updated_at FROM payments WHERE order_id = ?", o);
        assertNotNull(refunded.get("refunded_at"));
        assertEquals(refunded.get("updated_at"), refunded.get("refunded_at"), "refunded_at doit être le now() de la transaction, comme updated_at (déclencheur)");
        // un résultat inconnu n'est pas terminé : completed_at reste vide, puis la consultation le renseigne avec l'horloge de la base
        long u = order();
        service.create(request(u, 3_100, null), "clk-u-" + u, "unknown");
        assertNull(jdbc.queryForObject("SELECT a.completed_at FROM payment_attempts a JOIN payments p ON p.id = a.payment_id WHERE p.order_id = ?", OffsetDateTime.class, u));
        service.byOrder(u);
        var resolved = jdbc.queryForMap("SELECT a.completed_at, p.updated_at FROM payment_attempts a JOIN payments p ON p.id = a.payment_id WHERE p.order_id = ?", u);
        assertEquals(resolved.get("updated_at"), resolved.get("completed_at"));
    }
}
