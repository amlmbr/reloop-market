package com.reloop.stock.dto;

import jakarta.validation.constraints.Min;
import jakarta.validation.constraints.NotNull;

/** Ajustement de stock : seuil de réapprovisionnement et/ou variation de quantité, avec motif. */
public record StockAdjustmentRequest(@NotNull Long warehouseId, @Min(0) Integer reorderThreshold, Integer quantityDelta, String reason) {}
