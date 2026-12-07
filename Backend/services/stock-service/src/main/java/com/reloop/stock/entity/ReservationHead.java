package com.reloop.stock.entity;

import java.time.OffsetDateTime;
import java.util.UUID;

/** En-tête d'une ligne de la table reservations ; les lignes reservation_items sont lues séparément puis assemblées par ReservationMapper. */
public record ReservationHead(Long orderId, UUID repairId, String status, OffsetDateTime expiresAt) {}
