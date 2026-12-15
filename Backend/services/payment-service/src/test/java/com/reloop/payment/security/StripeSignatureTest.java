package com.reloop.payment.security;

import static org.junit.jupiter.api.Assertions.assertFalse;
import static org.junit.jupiter.api.Assertions.assertTrue;

import java.time.Instant;
import org.junit.jupiter.api.Test;

/** Signature des webhooks : message valide accepté ; corps modifié, mauvais secret, message trop ancien (rejeu) ou en-tête absent refusés. */
class StripeSignatureTest {
    private static final String SIGNING_VALUE = "whsec_test_secret";
    private static final String BODY = "{\"type\":\"checkout.session.completed\"}";
    private static final Instant NOW = Instant.ofEpochSecond(1_800_000_000L);

    @Test
    void acceptsAValidSignature() {
        assertTrue(StripeSignature.verify(BODY, StripeSignature.sign(BODY, NOW.getEpochSecond(), SIGNING_VALUE), SIGNING_VALUE, 300, NOW));
    }

    @Test
    void refusesATamperedBody() {
        assertFalse(StripeSignature.verify(BODY + " ", StripeSignature.sign(BODY, NOW.getEpochSecond(), SIGNING_VALUE), SIGNING_VALUE, 300, NOW));
    }

    @Test
    void refusesAnotherSecret() {
        assertFalse(StripeSignature.verify(BODY, StripeSignature.sign(BODY, NOW.getEpochSecond(), "whsec_autre"), SIGNING_VALUE, 300, NOW));
    }

    @Test
    void refusesAReplayedOldMessage() {
        assertFalse(StripeSignature.verify(BODY, StripeSignature.sign(BODY, NOW.getEpochSecond() - 301, SIGNING_VALUE), SIGNING_VALUE, 300, NOW));
    }

    @Test
    void refusesMissingOrMalformedHeaders() {
        assertFalse(StripeSignature.verify(BODY, null, SIGNING_VALUE, 300, NOW));
        assertFalse(StripeSignature.verify(BODY, "v1=abcd", SIGNING_VALUE, 300, NOW));
        assertFalse(StripeSignature.verify(BODY, "t=abc,v1=zz", SIGNING_VALUE, 300, NOW));
        assertFalse(StripeSignature.verify(BODY, StripeSignature.sign(BODY, NOW.getEpochSecond(), SIGNING_VALUE), "", 300, NOW));
    }

    @Test
    void acceptsWhenOneOfSeveralSignaturesMatches() {
        String good = StripeSignature.sign(BODY, NOW.getEpochSecond(), SIGNING_VALUE);
        assertTrue(StripeSignature.verify(BODY, good + ",v1=00ff", SIGNING_VALUE, 300, NOW));
    }
}
