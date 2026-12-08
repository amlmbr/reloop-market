package com.reloop.orders.dto;

import java.util.List;

/** Devis d'un panier : mêmes règles de prix que la commande. `listTotalCents` = total avant remise. */
public record QuoteResponse(List<Line> lines, long listTotalCents, long discountCents, long totalCents, String currency) {
    public record Line(int productId, int quantity, long listUnitPriceCents, long unitPriceCents, int discountPercent, Integer withProductId,
                       long lineTotalCents) {}
}
