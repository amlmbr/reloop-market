package com.reloop.payment.dto;

import jakarta.validation.constraints.Min;
import jakarta.validation.constraints.NotBlank;
import jakarta.validation.constraints.NotNull;
import jakarta.validation.constraints.Pattern;

/** Aucune donnée de carte : seulement la commande, le montant et la devise. */
public record CreatePaymentRequest(@NotNull Long orderId, @NotNull @Min(1) Long amountCents,
                                   @NotBlank @Pattern(regexp = "[A-Z]{3}") String currency, Boolean businessRetry) {}
