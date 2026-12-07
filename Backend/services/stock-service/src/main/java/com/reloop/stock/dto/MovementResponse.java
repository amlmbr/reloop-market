package com.reloop.stock.dto;

import java.time.OffsetDateTime;
import java.util.UUID;

/** Mouvement du journal (DELTAS : jamais des instantanés de stock). */
public record MovementResponse(long id, int productId, long warehouseId, String movementType, int quantityDelta, int reservedDelta,
                           UUID reservationId, String reference, OffsetDateTime occurredAt) {}
