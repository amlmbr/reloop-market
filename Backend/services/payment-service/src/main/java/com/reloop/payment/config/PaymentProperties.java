package com.reloop.payment.config;

import org.springframework.boot.context.properties.ConfigurationProperties;

/** Réglages du fournisseur simulé (reloop.payments.*) : seuil de refus, activation des simulations de test, durée de la « réponse lente ». */
@ConfigurationProperties("reloop.payments")
public record PaymentProperties(long declineAboveCents, boolean simulationEnabled, long slowMillis) {}
