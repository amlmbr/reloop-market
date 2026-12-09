package com.reloop.payment.entity;

import java.util.UUID;

/** Ligne de la table payments (une par commande). Lue par PaymentRepository, jamais renvoyée telle quelle par l'API : voir PaymentMapper. */
public record Payment(UUID id, long orderId, long amountCents, String currency, String status, String provider, String providerReference,
                      String checkoutSessionId, String checkoutUrl, java.time.Instant checkoutExpiresAt) {}
