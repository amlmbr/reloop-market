package com.reloop.stock.dto;

/** Ligne d'une réservation : référence, entrepôt et quantité retenue. */
public record ReservationItemResponse(int productId, long warehouseId, int quantity) {}
