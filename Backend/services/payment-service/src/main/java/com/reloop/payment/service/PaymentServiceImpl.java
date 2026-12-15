package com.reloop.payment.service;

import java.sql.SQLException;
import java.time.Instant;
import java.time.OffsetDateTime;
import java.util.LinkedHashMap;
import java.util.Map;
import java.util.Optional;
import java.util.UUID;

import com.reloop.common.event.OutboxWriter;
import com.reloop.common.exception.ApiException;
import com.reloop.payment.client.StripeEvents;
import com.reloop.payment.client.StripeGateway;
import com.reloop.payment.config.PaymentProperties;
import com.reloop.payment.dto.CreatePaymentRequest;
import com.reloop.payment.dto.PaymentResponse;
import com.reloop.payment.entity.Payment;
import com.reloop.payment.entity.PaymentAttempt;
import com.reloop.payment.mapper.PaymentMapper;
import com.reloop.payment.repository.PaymentRepository;
import com.reloop.payment.security.StripeSignature;
import lombok.RequiredArgsConstructor;
import org.springframework.dao.DataIntegrityViolationException;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Transactional;

/**
 * Paiement SIMULÉ ou Stripe (mode test). Un paiement par commande (UNIQUE order_id) ; chaque tentative métier est une ligne payment_attempts.
 *  - répétition TECHNIQUE (même Idempotency-Key) : rejouée par IdempotencyService, aucune nouvelle tentative ;
 *  - nouvelle tentative APRÈS REFUS : business_retry=true explicite, nouveau numéro de tentative ;
 *  - une seule tentative réussie possible par paiement (index unique) : pas de double paiement ;
 *  - résultat UNKNOWN (timeout / réponse perdue) : n'est PAS un refus ; GET consulte le résultat auprès du « fournisseur ».
 * Toute modification d'un paiement existant se fait sur la ligne VERROUILLÉE (SELECT … FOR UPDATE) ; l'événement d'outbox est écrit dans la même transaction.
 */
@Service
@RequiredArgsConstructor
public class PaymentServiceImpl implements PaymentService {
    private final PaymentRepository payments;
    private final OutboxWriter outbox;
    private final PaymentProperties props;
    private final StripeGateway stripe;

    @Override
    @Transactional
    public PaymentResponse create(CreatePaymentRequest in, String idemKey, String simulate) {
        String mode = props.simulationEnabled() && simulate != null ? simulate : "";
        boolean retry = Boolean.TRUE.equals(in.businessRetry());
        Optional<Payment> existing = payments.lockByOrderId(in.orderId());
        Payment payment;
        if (existing.isEmpty()) {
            payment = Payment.pending(in.orderId(), in.amountCents(), in.currency(), props.stripeEnabled() ? "STRIPE" : "SIMULATED");
            try {
                payments.saveAndFlush(payment);   // l'INSERT part ici : la violation d'unicité doit se produire dans ce bloc
            } catch (DataIntegrityViolationException e) { // première demande concurrente pour la même commande
                if (isUniqueViolation(e)) throw new ApiException(409, "PAYMENT_IN_PROGRESS", "un paiement est déjà en cours pour cette commande");
                throw e;
            }
        } else {
            payment = existing.get();
            if (payment.getAmountCents() != in.amountCents().longValue() || !payment.getCurrency().equals(in.currency())) {
                throw new ApiException(409, "PAYMENT_AMOUNT_MISMATCH", "un paiement existe déjà pour cette commande avec un autre montant");
            }
            switch (payment.getStatus()) {
                case "SUCCEEDED" -> throw new ApiException(409, "ALREADY_PAID", "cette commande est déjà payée");
                case "REFUNDED" -> throw new ApiException(409, "ALREADY_REFUNDED", "ce paiement a déjà été remboursé");
                case "PENDING", "UNKNOWN" -> throw new ApiException(409, "PAYMENT_IN_PROGRESS", "résultat du paiement non connu : consulter GET /v1/payments");
                case "DECLINED" -> {
                    if (!retry) throw new ApiException(409, "PAYMENT_ALREADY_DECLINED", "paiement refusé : une nouvelle tentative doit être explicite (business_retry)");
                }
                default -> throw new IllegalStateException(payment.getStatus());
            }
            payment.restartAfterDecline();
        }
        PaymentAttempt attempt = payment.addAttempt(payment.nextAttemptNo(), idemKey);
        payments.flush();
        if (props.stripeEnabled()) return toResponse(payment);   // fournisseur réel : le résultat vient de la page de paiement hébergée (session, puis consultation ou webhook)

        // « Fournisseur » simulé : décision déterministe, jamais aléatoire.
        String outcome;
        String reason = null;
        if (mode.equals("unknown")) outcome = "UNKNOWN";
        else if (mode.equals("decline")) { outcome = "DECLINED"; reason = "SIMULATED_DECLINE"; }
        else if (in.amountCents() > props.declineAboveCents()) { outcome = "DECLINED"; reason = "AMOUNT_LIMIT_SIMULATED"; }
        else outcome = "SUCCEEDED";
        String ref = outcome.equals("SUCCEEDED") ? "SIM-" + attempt.getId().toString().substring(0, 8).toUpperCase() : null;
        finish(payment, attempt, outcome, ref, reason);
        return toResponse(payment);
    }

    /**
     * Remboursement SIMULÉ d'un paiement réussi (annulation avant la prise en charge du colis). Rejouable : un paiement déjà remboursé renvoie son état,
     * sans second remboursement ; tout autre état que SUCCEEDED est refusé (409).
     */
    @Override
    @Transactional
    public PaymentResponse refund(UUID id, String reason) {
        Payment payment = payments.lockById(id).orElseThrow(() -> new ApiException(404, "NOT_FOUND", "paiement introuvable"));
        if ("REFUNDED".equals(payment.getStatus())) return toResponse(payment);
        if (!"SUCCEEDED".equals(payment.getStatus())) {
            throw new ApiException(409, "NOT_REFUNDABLE", "seul un paiement réussi peut être remboursé (état : " + payment.getStatus() + ")");
        }
        String reference = "STRIPE".equals(payment.getProvider()) ? stripe.refund(payment.getProviderReference(), "refund-" + id)
                : "SIM-REFUND-" + UUID.randomUUID().toString().substring(0, 8).toUpperCase();
        if (!payment.refund(reference, reason, OffsetDateTime.now())) throw new ApiException(409, "NOT_REFUNDABLE", "le paiement a changé d'état pendant le remboursement");
        Map<String, Object> payload = new LinkedHashMap<>();
        payload.put("payment_id", id.toString());
        payload.put("order_id", payment.getOrderId());
        payload.put("amount_cents", payment.getAmountCents());
        payload.put("currency", payment.getCurrency());
        payload.put("provider", payment.getProvider());
        payload.put("refund_reference", reference);
        payload.put("reason", reason);
        outbox.write("payment.refunded", "payment", id.toString(), payload);
        payments.flush();
        return toResponse(payment);
    }

    /** Consultation du résultat. Un UNKNOWN est résolu par le fournisseur simulé (succès) : réponse perdue, pas refus. */
    @Override
    @Transactional
    public Optional<PaymentResponse> byOrder(long orderId) {
        return payments.findIdByOrderId(orderId).map(this::resolveAndLoad);
    }

    @Override
    @Transactional
    public PaymentResponse byId(UUID id) {
        if (!payments.existsById(id)) throw new ApiException(404, "NOT_FOUND", "paiement introuvable");
        return resolveAndLoad(id);
    }

    private PaymentResponse resolveAndLoad(UUID id) {
        Payment payment = payments.lockById(id).orElseThrow();
        if ("UNKNOWN".equals(payment.getStatus())) {
            PaymentAttempt attempt = payment.unknownAttempt().orElseThrow();
            finish(payment, attempt, "SUCCEEDED", "SIM-" + attempt.getId().toString().substring(0, 8).toUpperCase(), null);
        }
        if ("STRIPE".equals(payment.getProvider()) && "PENDING".equals(payment.getStatus()) && payment.getCheckoutSessionId() != null) syncWithStripe(payment);
        return toResponse(payment);
    }

    /** Relit la session chez Stripe : payée -> SUCCEEDED (référence = intention de paiement) ; expirée -> DECLINED ; ouverte -> reste en attente. Idempotent. */
    private void syncWithStripe(Payment payment) {
        StripeGateway.Session s = stripe.retrieve(payment.getCheckoutSessionId());
        PaymentAttempt attempt = payment.pendingAttempt().orElse(null);
        if (attempt == null) return;
        if ("paid".equals(s.paymentStatus()) && s.paymentIntent() != null) finish(payment, attempt, "SUCCEEDED", s.paymentIntent(), null);
        else if ("expired".equals(s.status())) finish(payment, attempt, "DECLINED", null, "CHECKOUT_EXPIRED");
    }

    /**
     * Page de paiement hébergée par Stripe pour un paiement en attente. Créée à la demande (le retour dépend de la plateforme : web ou application native) ;
     * une session encore valable plus de 2 minutes est renvoyée telle quelle, une session expirée est remplacée.
     */
    @Override
    @Transactional
    public PaymentResponse checkoutSession(UUID id, String platform) {
        if (!props.stripeEnabled()) throw new ApiException(409, "NO_CHECKOUT", "paiement simulé : aucune page de paiement");
        Payment p = payments.lockById(id).orElseThrow(() -> new ApiException(404, "NOT_FOUND", "paiement introuvable"));
        if (!"PENDING".equals(p.getStatus())) throw new ApiException(409, "NOT_PAYABLE", "ce paiement n'est plus en attente (état : " + p.getStatus() + ")");
        if (p.hasCheckoutValidFor(120, Instant.now())) return toResponse(p);
        String base = "native".equals(platform) ? props.stripe().returnUrlNative() : props.stripe().returnUrlWeb();
        StripeGateway.Session s = stripe.createCheckoutSession(p.getOrderId(), p.getAmountCents(), p.getCurrency(), base + (base.contains("?") ? "&" : "?") + "order=" + p.getOrderId(),
                "order-" + p.getOrderId() + "-session-" + UUID.randomUUID());
        p.attachCheckoutSession(s.id(), s.url(), Instant.ofEpochSecond(s.expiresAt()));
        payments.flush();
        return toResponse(p);
    }

    /** Webhook Stripe : la signature est vérifiée sur le corps BRUT ; l'événement ne sert que de déclencheur, l'état vient de la relecture de la session (idempotent). */
    @Override
    @Transactional
    public void stripeWebhook(String payload, String signature) {
        String secret = props.stripe() == null ? null : props.stripe().webhookSecret();
        if (!StripeSignature.verify(payload, signature, secret, 300, Instant.now())) throw new ApiException(400, "BAD_SIGNATURE", "signature du webhook invalide");
        String type = StripeEvents.type(payload);
        String sessionId = StripeEvents.sessionId(payload);
        if (type != null && type.startsWith("checkout.session.") && sessionId != null) payments.findIdByCheckoutSessionId(sessionId).ifPresent(this::resolveAndLoad);
    }

    /** Clôt la tentative, fixe le résultat du paiement et écrit l'événement d'outbox dans la même transaction (jamais l'un sans l'autre). */
    private void finish(Payment payment, PaymentAttempt attempt, String outcome, String ref, String reason) {
        attempt.complete(outcome, ref, reason, OffsetDateTime.now());
        payment.recordOutcome(outcome, ref);
        if (outcome.equals("SUCCEEDED") || outcome.equals("DECLINED")) {
            Map<String, Object> payload = new LinkedHashMap<>();
            payload.put("payment_id", payment.getId().toString());
            payload.put("order_id", payment.getOrderId());
            payload.put("attempt_no", attempt.getAttemptNo());
            payload.put("amount_cents", payment.getAmountCents());
            payload.put("currency", payment.getCurrency());
            payload.put("provider", payment.getProvider());
            if (reason != null) payload.put("decline_reason", reason);
            outbox.write(outcome.equals("SUCCEEDED") ? "payment.succeeded" : "payment.declined", "payment", payment.getId().toString(), payload);
        }
        payments.flush();
    }

    private PaymentResponse toResponse(Payment payment) {
        return PaymentMapper.toResponse(payment, payment.getAttempts());
    }

    private static boolean isUniqueViolation(DataIntegrityViolationException e) {
        return e.getMostSpecificCause() instanceof SQLException s && "23505".equals(s.getSQLState());
    }
}
