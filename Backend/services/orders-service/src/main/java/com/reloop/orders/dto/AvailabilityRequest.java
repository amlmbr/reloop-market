package com.reloop.orders.dto;

import jakarta.validation.constraints.NotNull;

/** Disponibilité déclarée par le livreur lui-même. */
public record AvailabilityRequest(@NotNull Boolean available) {}
