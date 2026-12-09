package com.reloop.orders.dto;

/** Page de paiement hébergée par le fournisseur : le client y saisit sa carte (jamais dans ReLoop). */
public record PaymentSessionResponse(String provider, String checkoutUrl, String checkoutExpiresAt) {}
