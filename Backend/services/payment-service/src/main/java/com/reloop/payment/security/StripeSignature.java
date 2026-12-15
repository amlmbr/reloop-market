package com.reloop.payment.security;

import java.nio.charset.StandardCharsets;
import java.security.MessageDigest;
import java.time.Instant;
import javax.crypto.Mac;
import javax.crypto.spec.SecretKeySpec;

/**
 * Vérification de la signature d'un webhook Stripe (en-tête `Stripe-Signature: t=<horodatage>,v1=<HMAC-SHA256 hexadécimal>[,v1=…]`).
 * Le message signé est « <horodatage>.<corps brut> » ; l'horodatage doit être récent (rejeu refusé) et la comparaison se fait à temps constant.
 */
public final class StripeSignature {
    private StripeSignature() {}

    public static boolean verify(String payload, String header, String secret, long toleranceSeconds, Instant now) {
        if (payload == null || header == null || secret == null || secret.isBlank()) return false;
        String timestamp = null;
        java.util.List<String> signatures = new java.util.ArrayList<>();
        for (String part : header.split(",")) {
            String[] kv = part.trim().split("=", 2);
            if (kv.length != 2) continue;
            if (kv[0].equals("t")) timestamp = kv[1];
            else if (kv[0].equals("v1")) signatures.add(kv[1]);
        }
        if (timestamp == null || signatures.isEmpty()) return false;
        long t;
        try { t = Long.parseLong(timestamp); } catch (NumberFormatException e) { return false; }
        if (Math.abs(now.getEpochSecond() - t) > toleranceSeconds) return false;
        byte[] expected = hmac(timestamp + "." + payload, secret);
        for (String s : signatures) {
            if (MessageDigest.isEqual(expected, hex(s))) return true;
        }
        return false;
    }

    /** Signature attendue (utilisée par les tests pour fabriquer un message valide). */
    public static String sign(String payload, long timestamp, String secret) {
        StringBuilder sb = new StringBuilder();
        for (byte b : hmac(timestamp + "." + payload, secret)) sb.append(String.format("%02x", b));
        return "t=" + timestamp + ",v1=" + sb;
    }

    private static byte[] hmac(String message, String secret) {
        try {
            Mac mac = Mac.getInstance("HmacSHA256");
            mac.init(new SecretKeySpec(secret.getBytes(StandardCharsets.UTF_8), "HmacSHA256"));
            return mac.doFinal(message.getBytes(StandardCharsets.UTF_8));
        } catch (java.security.GeneralSecurityException e) {
            throw new IllegalStateException(e);
        }
    }

    private static byte[] hex(String s) {
        if (s.length() % 2 != 0) return new byte[0];
        byte[] out = new byte[s.length() / 2];
        for (int i = 0; i < out.length; i++) {
            int hi = Character.digit(s.charAt(2 * i), 16), lo = Character.digit(s.charAt(2 * i + 1), 16);
            if (hi < 0 || lo < 0) return new byte[0];
            out[i] = (byte) (hi * 16 + lo);
        }
        return out;
    }
}
