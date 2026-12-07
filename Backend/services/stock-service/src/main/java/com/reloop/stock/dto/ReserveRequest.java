package com.reloop.stock.dto;

import jakarta.validation.Valid;
import jakarta.validation.constraints.NotEmpty;
import jakarta.validation.constraints.NotNull;
import java.util.List;

/** Demande de réservation de stock pour une commande. */
public record ReserveRequest(@NotNull Long orderId, @NotEmpty @Valid List<ReservationLineRequest> items) {}
