package com.reloop.payment.service;

import java.util.Optional;
import java.util.UUID;

import com.reloop.payment.dto.CreatePaymentRequest;
import com.reloop.payment.dto.PaymentResponse;

/**
 * Cas d'usage du paiement. Chaque méthode est UNE transaction locale (@Transactional dans l'implémentation) ; la compensation de la saga de commande
 * (remboursement, libération du stock) reste pilotée par orders-service, qui appelle ce service par REST.
 */
public interface PaymentService {

    /** Crée le paiement d'une commande, ou sa nouvelle tentative explicite après un refus. */
    PaymentResponse create(CreatePaymentRequest in, String idemKey, String simulate);

    /** Remboursement d'un paiement réussi ; rejouable (un paiement déjà remboursé renvoie son état). */
    PaymentResponse refund(UUID id, String reason);

    /** Consultation par commande ; résout au passage un résultat UNKNOWN ou une session Stripe en attente. */
    Optional<PaymentResponse> byOrder(long orderId);

    PaymentResponse byId(UUID id);

    /** Page de paiement hébergée par Stripe (mode test) pour un paiement en attente. */
    PaymentResponse checkoutSession(UUID id, String platform);

    /** Webhook Stripe : signature vérifiée sur le corps brut, l'état vient de la relecture de la session. */
    void stripeWebhook(String payload, String signature);
}
