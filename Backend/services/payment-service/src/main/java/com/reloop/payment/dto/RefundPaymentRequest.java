package com.reloop.payment.dto;

import jakarta.validation.constraints.NotBlank;
import jakarta.validation.constraints.Pattern;
import jakarta.validation.constraints.Size;

/** Remboursement simulé : seulement un code technique de motif (le motif détaillé du client reste dans orders-service). */
public record RefundPaymentRequest(@NotBlank @Size(max = 60) @Pattern(regexp = "[A-Z_]+") String reason) {}
