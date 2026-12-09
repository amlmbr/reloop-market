package com.reloop.payment.repository;

import java.util.List;
import java.util.Optional;
import java.util.UUID;

import com.reloop.payment.entity.Payment;
import com.reloop.payment.entity.PaymentAttempt;
import org.springframework.jdbc.core.simple.JdbcClient;
import org.springframework.stereotype.Repository;

/** Accès SQL au schéma `payments` (seul propriétaire : payment-service). Les transactions sont ouvertes par la couche services. */
@Repository
public class PaymentRepository {
    private static final String COLS = "id, order_id, amount_cents, currency, status, provider, provider_reference, checkout_session_id, checkout_url, checkout_expires_at";

    private final JdbcClient jdbc;

    public PaymentRepository(JdbcClient jdbc) { this.jdbc = jdbc; }

    private static Payment row(java.sql.ResultSet rs, int n) throws java.sql.SQLException {
        java.sql.Timestamp exp = rs.getTimestamp(10);
        return new Payment(rs.getObject(1, UUID.class), rs.getLong(2), rs.getLong(3), rs.getString(4), rs.getString(5), rs.getString(6), rs.getString(7),
                rs.getString(8), rs.getString(9), exp == null ? null : exp.toInstant());
    }

    /** Verrou de ligne : deux demandes concurrentes pour la même commande sont sérialisées. */
    public Optional<Payment> findByOrderIdForUpdate(long orderId) {
        return jdbc.sql("SELECT " + COLS + " FROM payments WHERE order_id = ? FOR UPDATE").param(orderId).query(PaymentRepository::row).optional();
    }

    public Optional<UUID> findIdByOrderId(long orderId) {
        return jdbc.sql("SELECT id FROM payments WHERE order_id = ?").param(orderId).query(UUID.class).optional();
    }

    public boolean exists(UUID id) {
        return jdbc.sql("SELECT count(*) FROM payments WHERE id = ?").param(id).query(Integer.class).single() > 0;
    }

    public Payment findByIdForUpdate(UUID id) {
        return jdbc.sql("SELECT " + COLS + " FROM payments WHERE id = ? FOR UPDATE").param(id).query(PaymentRepository::row).single();
    }

    public Payment findById(UUID id) {
        return jdbc.sql("SELECT " + COLS + " FROM payments WHERE id = ?").param(id).query(PaymentRepository::row).single();
    }

    /** Lève DuplicateKeyException si un paiement existe déjà pour cette commande (UNIQUE order_id). */
    public void insertPending(UUID id, long orderId, long amountCents, String currency, String provider) {
        jdbc.sql("INSERT INTO payments (id, order_id, amount_cents, currency, status, provider) VALUES (?, ?, ?, ?, 'PENDING', ?)")
                .params(id, orderId, amountCents, currency, provider).update();
    }

    public void markPending(UUID paymentId) {
        jdbc.sql("UPDATE payments SET status = 'PENDING', checkout_session_id = NULL, checkout_url = NULL, checkout_expires_at = NULL, version = version + 1 WHERE id = ?").param(paymentId).update();
    }

    public void updateOutcome(UUID paymentId, String outcome, String providerReference) {
        jdbc.sql("UPDATE payments SET status = ?, provider_reference = ?, version = version + 1 WHERE id = ?")
                .params(outcome, providerReference, paymentId).update();
    }

    /** Passe SUCCEEDED -> REFUNDED ; renvoie 0 si le paiement n'était pas à l'état SUCCEEDED (déjà remboursé, refusé, inconnu). */
    public int refund(UUID paymentId, String reference, String reason) {
        return jdbc.sql("UPDATE payments SET status = 'REFUNDED', refunded_at = now(), refund_reference = ?, refund_reason = ?, version = version + 1 WHERE id = ? AND status = 'SUCCEEDED'")
                .params(reference, reason, paymentId).update();
    }

    /** Enregistre la session de paiement du fournisseur (une seule à la fois : la précédente est remplacée quand elle a expiré). */
    public void saveSession(UUID paymentId, String sessionId, String url, java.time.Instant expiresAt) {
        jdbc.sql("UPDATE payments SET checkout_session_id = ?, checkout_url = ?, checkout_expires_at = ?, version = version + 1 WHERE id = ?")
                .params(sessionId, url, java.sql.Timestamp.from(expiresAt), paymentId).update();
    }

    public Optional<UUID> findIdBySession(String sessionId) {
        return jdbc.sql("SELECT id FROM payments WHERE checkout_session_id = ?").param(sessionId).query(UUID.class).optional();
    }

    /** Tentative encore en attente du fournisseur (la plus récente). */
    public Optional<UUID> pendingAttemptId(UUID paymentId) {
        return jdbc.sql("SELECT id FROM payment_attempts WHERE payment_id = ? AND status = 'PENDING' ORDER BY attempt_no DESC LIMIT 1").param(paymentId).query(UUID.class).optional();
    }

    public int nextAttemptNo(UUID paymentId) {
        return jdbc.sql("SELECT COALESCE(max(attempt_no), 0) + 1 FROM payment_attempts WHERE payment_id = ?").param(paymentId).query(Integer.class).single();
    }

    public void insertAttempt(UUID attemptId, UUID paymentId, int attemptNo, String idemKey, boolean businessRetry) {
        jdbc.sql("INSERT INTO payment_attempts (id, payment_id, attempt_no, idem_key, is_business_retry, status) VALUES (?, ?, ?, ?, ?, 'PENDING')")
                .params(attemptId, paymentId, attemptNo, idemKey, businessRetry).update();
    }

    public void completeAttempt(UUID attemptId, String outcome, String providerReference, String declineReason) {
        jdbc.sql("UPDATE payment_attempts SET status = ?, provider_reference = ?, decline_reason = ?, completed_at = CASE WHEN ? = 'UNKNOWN' THEN NULL ELSE now() END WHERE id = ?")
                .params(outcome, providerReference, declineReason, outcome, attemptId).update();
    }

    public UUID lastUnknownAttemptId(UUID paymentId) {
        return jdbc.sql("SELECT id FROM payment_attempts WHERE payment_id = ? AND status = 'UNKNOWN' ORDER BY attempt_no DESC LIMIT 1")
                .param(paymentId).query(UUID.class).single();
    }

    public int attemptNo(UUID attemptId) {
        return jdbc.sql("SELECT attempt_no FROM payment_attempts WHERE id = ?").param(attemptId).query(Integer.class).single();
    }

    public List<PaymentAttempt> attempts(UUID paymentId) {
        return jdbc.sql("SELECT attempt_no, status, is_business_retry FROM payment_attempts WHERE payment_id = ? ORDER BY attempt_no")
                .param(paymentId).query((rs, n) -> new PaymentAttempt(rs.getInt(1), rs.getString(2), rs.getBoolean(3))).list();
    }
}
