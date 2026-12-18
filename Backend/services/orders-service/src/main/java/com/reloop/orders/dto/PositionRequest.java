package com.reloop.orders.dto;

import jakarta.validation.constraints.DecimalMax;
import jakarta.validation.constraints.DecimalMin;
import jakarta.validation.constraints.Max;
import jakarta.validation.constraints.Min;
import jakarta.validation.constraints.NotNull;

/** Position envoyée par le livreur ; `simulated` signale un trajet de démonstration, affiché comme tel au client. */
public record PositionRequest(@NotNull @DecimalMin("-90") @DecimalMax("90") Double latitude, @NotNull @DecimalMin("-180") @DecimalMax("180") Double longitude,
                              @Min(0) @Max(100000) Integer accuracyM, Boolean simulated) {}
