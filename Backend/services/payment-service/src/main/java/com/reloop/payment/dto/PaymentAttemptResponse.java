package com.reloop.payment.dto;

/** Une tentative de paiement d'une commande (le numéro 2 et suivants sont des nouvelles tentatives métier explicites). */
public record PaymentAttemptResponse(int attemptNo, String status, boolean isBusinessRetry) {}
