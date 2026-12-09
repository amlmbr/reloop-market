package com.reloop.payment.service;

import java.util.LinkedHashMap;
import java.util.Map;
import java.util.Optional;
import java.util.UUID;

import com.reloop.common.event.OutboxWriter;
import com.reloop.common.exception.ApiException;
import com.reloop.payment.config.PaymentProperties;
import com.reloop.payment.dto.CreatePaymentRequest;
import com.reloop.payment.dto.PaymentResponse;
import com.reloop.payment.entity.Payment;
import com.reloop.payment.mapper.PaymentMapper;
import com.reloop.payment.repository.PaymentRepository;
import org.springframework.dao.DuplicateKeyException;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Transactional;

/**
 * Paiement SIMULÉ. Un paiement par commande (UNIQUE order_id) ; chaque tentative métier est une ligne payment_attempts.
 *  - répétition TECHNIQUE (même Idempotency-Key) : rejouée par IdempotencyService, aucune nouvelle tentative ;
 *  - nouvelle tentative APRÈS REFUS : business_retry=true explicite, nouveau numéro de tentative ;
 *  - une seule tentative réussie possible par paiement (index unique) : pas de double paiement ;
 *  - résultat UNKNOWN (timeout / réponse perdue) : n'est PAS un refus ; GET consulte le résultat auprès du « fournisseur ».
 */
@Service
public class PaymentService {
    private final PaymentRepository repo;
    private final OutboxWriter outbox;
    private final PaymentProperties props;

    public PaymentService(PaymentRepository repo, OutboxWriter outbox, PaymentProperties props) {
        this.repo = repo;
        this.outbox = outbox;
        this.props = props;
    }

    public PaymentProperties props() { return props; }

    @Transactional
    public PaymentResponse create(CreatePaymentRequest in, String idemKey, String simulate) {
        String mode = props.simulationEnabled() && simulate != null ? simulate : "";
        boolean retry = Boolean.TRUE.equals(in.businessRetry());
        Optional<Payment> existing = repo.findByOrderIdForUpdate(in.orderId());
        UUID paymentId;
        int attemptNo;
        if (existing.isEmpty()) {
            paymentId = UUID.randomUUID();
            try {
                repo.insertPending(paymentId, in.orderId(), in.amountCents(), in.currency());
            } catch (DuplicateKeyException e) { // première demande concurrente pour la même commande
                throw new ApiException(409, "PAYMENT_IN_PROGRESS", "un paiement est déjà en cours pour cette commande");
            }
            attemptNo = 1;
        } else {
            Payment e = existing.get();
            paymentId = e.id();
            if (e.amountCents() != in.amountCents().longValue() || !e.currency().equals(in.currency())) {
                throw new ApiException(409, "PAYMENT_AMOUNT_MISMATCH", "un paiement existe déjà pour cette commande avec un autre montant");
            }
            switch (e.status()) {
                case "SUCCEEDED" -> throw new ApiException(409, "ALREADY_PAID", "cette commande est déjà payée");
                case "REFUNDED" -> throw new ApiException(409, "ALREADY_REFUNDED", "ce paiement a déjà été remboursé");
                case "PENDING", "UNKNOWN" -> throw new ApiException(409, "PAYMENT_IN_PROGRESS", "résultat du paiement non connu : consulter GET /v1/payments");
                case "DECLINED" -> {
                    if (!retry) throw new ApiException(409, "PAYMENT_ALREADY_DECLINED", "paiement refusé : une nouvelle tentative doit être explicite (business_retry)");
                }
                default -> throw new IllegalStateException(e.status());
            }
            attemptNo = repo.nextAttemptNo(paymentId);
            repo.markPending(paymentId);
        }
        UUID attemptId = UUID.randomUUID();
        repo.insertAttempt(attemptId, paymentId, attemptNo, idemKey, attemptNo > 1);

        // « Fournisseur » simulé : décision déterministe, jamais aléatoire.
        String outcome;
        String reason = null;
        if (mode.equals("unknown")) outcome = "UNKNOWN";
        else if (mode.equals("decline")) { outcome = "DECLINED"; reason = "SIMULATED_DECLINE"; }
        else if (in.amountCents() > props.declineAboveCents()) { outcome = "DECLINED"; reason = "AMOUNT_LIMIT_SIMULATED"; }
        else outcome = "SUCCEEDED";
        String ref = outcome.equals("SUCCEEDED") ? "SIM-" + attemptId.toString().substring(0, 8).toUpperCase() : null;
        finish(paymentId, attemptId, in, attemptNo, outcome, ref, reason);
        return load(paymentId);
    }

    /**
     * Remboursement SIMULÉ d'un paiement réussi (annulation avant la prise en charge du colis). Rejouable : un paiement déjà remboursé renvoie son état,
     * sans second remboursement ; tout autre état que SUCCEEDED est refusé (409).
     */
    @Transactional
    public PaymentResponse refund(UUID id, String reason) {
        if (!repo.exists(id)) throw new ApiException(404, "NOT_FOUND", "paiement introuvable");
        Payment row = repo.findByIdForUpdate(id);
        if ("REFUNDED".equals(row.status())) return load(id);
        if (!"SUCCEEDED".equals(row.status())) throw new ApiException(409, "NOT_REFUNDABLE", "seul un paiement réussi peut être remboursé (état : " + row.status() + ")");
        String reference = "SIM-REFUND-" + UUID.randomUUID().toString().substring(0, 8).toUpperCase();
        if (repo.refund(id, reference, reason) != 1) throw new ApiException(409, "NOT_REFUNDABLE", "le paiement a changé d'état pendant le remboursement");
        Map<String, Object> payload = new LinkedHashMap<>();
        payload.put("payment_id", id.toString());
        payload.put("order_id", row.orderId());
        payload.put("amount_cents", row.amountCents());
        payload.put("currency", row.currency());
        payload.put("provider", "SIMULATED");
        payload.put("refund_reference", reference);
        payload.put("reason", reason);
        outbox.write("payment.refunded", "payment", id.toString(), payload);
        return load(id);
    }

    /** Consultation du résultat. Un UNKNOWN est résolu par le fournisseur simulé (succès) : réponse perdue, pas refus. */
    @Transactional
    public Optional<PaymentResponse> byOrder(long orderId) {
        return repo.findIdByOrderId(orderId).map(this::resolveAndLoad);
    }

    @Transactional
    public PaymentResponse byId(UUID id) {
        if (!repo.exists(id)) throw new ApiException(404, "NOT_FOUND", "paiement introuvable");
        return resolveAndLoad(id);
    }

    private PaymentResponse resolveAndLoad(UUID id) {
        Payment row = repo.findByIdForUpdate(id);
        if ("UNKNOWN".equals(row.status())) {
            UUID attempt = repo.lastUnknownAttemptId(id);
            int no = repo.attemptNo(attempt);
            finish(id, attempt, new CreatePaymentRequest(row.orderId(), row.amountCents(), row.currency(), false), no, "SUCCEEDED",
                    "SIM-" + attempt.toString().substring(0, 8).toUpperCase(), null);
        }
        return load(id);
    }

    private void finish(UUID paymentId, UUID attemptId, CreatePaymentRequest in, int attemptNo, String outcome, String ref, String reason) {
        repo.completeAttempt(attemptId, outcome, ref, reason);
        repo.updateOutcome(paymentId, outcome, ref);
        if (outcome.equals("SUCCEEDED") || outcome.equals("DECLINED")) {
            Map<String, Object> payload = new LinkedHashMap<>();
            payload.put("payment_id", paymentId.toString());
            payload.put("order_id", in.orderId());
            payload.put("attempt_no", attemptNo);
            payload.put("amount_cents", in.amountCents());
            payload.put("currency", in.currency());
            payload.put("provider", "SIMULATED");
            if (reason != null) payload.put("decline_reason", reason);
            outbox.write(outcome.equals("SUCCEEDED") ? "payment.succeeded" : "payment.declined", "payment", paymentId.toString(), payload);
        }
    }

    private PaymentResponse load(UUID id) {
        return PaymentMapper.toResponse(repo.findById(id), repo.attempts(id));
    }
}
