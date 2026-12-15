package com.reloop.stock.repository;

import java.time.OffsetDateTime;
import java.util.UUID;

/** En-tête d'une réservation (projection : lue en base à chaque appel) ; les lignes sont lues séparément puis assemblées par ReservationMapper. */
public interface ReservationHead {
    Long getOrderId();
    UUID getRepairId();
    String getStatus();
    OffsetDateTime getExpiresAt();
}
