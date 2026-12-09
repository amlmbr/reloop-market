package com.reloop.orders.service;

import java.time.Instant;
import java.time.ZoneOffset;
import java.time.format.DateTimeFormatter;
import java.util.random.RandomGenerator;

/** Numéro de ticket de livraison : LIV-AAAAMMJJ-XXXXXX (6 caractères sans 0, O, 1, I, L). Unique en base ; une collision fait retirer un autre numéro. */
public final class TicketNumbers {
    private static final String ALPHABET = "ABCDEFGHJKMNPQRSTUVWXYZ23456789";
    private static final DateTimeFormatter DAY = DateTimeFormatter.ofPattern("yyyyMMdd").withZone(ZoneOffset.UTC);

    private TicketNumbers() {}

    public static String next(Instant now, RandomGenerator random) {
        StringBuilder suffix = new StringBuilder(6);
        for (int i = 0; i < 6; i++) suffix.append(ALPHABET.charAt(random.nextInt(ALPHABET.length())));
        return "LIV-" + DAY.format(now) + "-" + suffix;
    }
}
