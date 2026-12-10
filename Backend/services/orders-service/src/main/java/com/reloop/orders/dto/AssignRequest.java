package com.reloop.orders.dto;

import jakarta.validation.constraints.NotNull;
import jakarta.validation.constraints.Size;

/** Affectation ou réaffectation : `reason` est obligatoire pour une réaffectation (contrôlé par le service). */
public record AssignRequest(@NotNull Long courierId, @Size(max = 300) String reason) {}
