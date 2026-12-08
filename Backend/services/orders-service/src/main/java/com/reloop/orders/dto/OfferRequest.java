package com.reloop.orders.dto;

import jakarta.validation.constraints.Max;
import jakarta.validation.constraints.Min;
import jakarta.validation.constraints.NotNull;

/** Une paire « acheté avec » à publier : produit déclencheur, produit remisé, remise (1 à 30 %), score du modèle. */
public record OfferRequest(@NotNull @Min(1) Integer triggerProductId, @NotNull @Min(1) Integer offeredProductId,
                           @NotNull @Min(1) @Max(30) Integer discountPercent, @NotNull Double score) {}
