package com.reloop.orders.dto;

import jakarta.validation.constraints.NotBlank;
import jakarta.validation.constraints.Pattern;

/** Plateforme du client (web ou application native) : décide de la page de retour après le paiement. */
public record PaymentSessionRequest(@NotBlank @Pattern(regexp = "web|native") String platform) {}
