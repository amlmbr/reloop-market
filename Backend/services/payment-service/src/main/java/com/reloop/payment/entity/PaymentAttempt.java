package com.reloop.payment.entity;

/** Ligne de la table payment_attempts. */
public record PaymentAttempt(int attemptNo, String status, boolean businessRetry) {}
