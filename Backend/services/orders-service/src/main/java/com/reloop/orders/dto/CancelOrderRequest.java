package com.reloop.orders.dto;

import jakarta.validation.constraints.NotNull;
import jakarta.validation.constraints.Pattern;
import jakarta.validation.constraints.Size;

/** Annulation avant la prise en charge par le livreur : le motif est obligatoire ; « OTHER » exige un texte. */
public record CancelOrderRequest(@NotNull @Pattern(regexp = "CHANGED_MIND|ORDERED_BY_MISTAKE|FOUND_BETTER_PRICE|DELIVERY_TOO_LONG|WRONG_PRODUCT|OTHER") String reasonCode,
                                 @Size(max = 300) String reasonText) {}
