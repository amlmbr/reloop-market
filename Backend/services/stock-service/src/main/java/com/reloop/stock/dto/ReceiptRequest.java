package com.reloop.stock.dto;

import jakarta.validation.constraints.Max;
import jakarta.validation.constraints.Min;
import jakarta.validation.constraints.NotNull;

/** Réception de stock : quantité reçue d'une référence dans un entrepôt. */
public record ReceiptRequest(@NotNull @Min(1) Integer productId, @NotNull Long warehouseId,
                               @NotNull @Min(1) @Max(1000000) Integer quantity, String reference) {}
