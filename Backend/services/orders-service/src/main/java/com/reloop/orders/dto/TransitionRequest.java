package com.reloop.orders.dto;

import jakarta.validation.constraints.NotBlank;

/** Transition manuelle du statut d'une commande (logistique). */
public record TransitionRequest(@NotBlank String to) {}
