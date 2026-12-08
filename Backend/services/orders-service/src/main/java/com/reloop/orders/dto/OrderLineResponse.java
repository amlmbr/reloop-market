package com.reloop.orders.dto;

/** Ligne de commande (prix figés au moment de la commande). */
public record OrderLineResponse(int productId, String sku, String name, int quantity, long unitPriceCents, long lineTotalCents,
                                long listUnitPriceCents, int discountPercent) {}
