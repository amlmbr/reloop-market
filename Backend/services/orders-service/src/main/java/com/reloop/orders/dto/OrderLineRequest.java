package com.reloop.orders.dto;

import jakarta.validation.constraints.Max;
import jakarta.validation.constraints.Min;
import jakarta.validation.constraints.NotNull;

/** Aucun prix ni total en entrée : le serveur les lit dans le catalogue et calcule le total. */
public record OrderLineRequest(@NotNull @Min(1) Integer productId, @NotNull @Min(1) @Max(10000) Integer quantity) {}
