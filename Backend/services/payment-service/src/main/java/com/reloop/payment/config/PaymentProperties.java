package com.reloop.payment.config;

import org.springframework.boot.context.properties.ConfigurationProperties;

/**
 * Réglages du paiement (reloop.payments.*) : fournisseur (simulated | stripe), seuil de refus et simulations de test du fournisseur simulé, et réglages de Stripe
 * (mode test : clé secrète sk_test_…, secret de signature des webhooks, pages de retour). Les clés viennent de l'environnement, jamais d'un fichier versionné.
 */
@ConfigurationProperties("reloop.payments")
public record PaymentProperties(long declineAboveCents, boolean simulationEnabled, long slowMillis, String provider, Stripe stripe) {

    /** Réglages Stripe. `baseUrl` n'est changé que par les tests (faux serveur local). */
    public record Stripe(String secretKey, String webhookSecret, String baseUrl, String returnUrlWeb, String returnUrlNative, int sessionMinutes) {}

    public boolean stripeEnabled() { return "stripe".equalsIgnoreCase(provider); }
}
