package com.reloop.stock.dto;

import jakarta.validation.constraints.Min;
import jakarta.validation.constraints.NotBlank;
import jakarta.validation.constraints.NotNull;
import jakarta.validation.constraints.Size;

// ---- exemplaires et traçabilité (incrément 5) ----
/** Réception d'un exemplaire : référence, entrepôt, numéro de série et origine. */
public record CreateUnitRequest(@NotNull @Min(1) Integer productId, @NotNull Long warehouseId, @NotBlank @Size(max = 80) String serialNumber,
                            @Size(max = 300) String origin) {}
