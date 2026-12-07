package com.reloop.stock.dto;

import jakarta.validation.constraints.Max;
import jakarta.validation.constraints.Min;
import jakarta.validation.constraints.NotNull;

/** Ligne d'une demande de réservation : référence et quantité (jamais de prix). */
public record ReservationLineRequest(@NotNull @Min(1) Integer productId, @NotNull @Min(1) @Max(10000) Integer quantity) {}
