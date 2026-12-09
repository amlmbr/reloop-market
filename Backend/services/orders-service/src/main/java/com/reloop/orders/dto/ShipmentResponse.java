package com.reloop.orders.dto;

import java.time.OffsetDateTime;
import java.util.List;

/**
 * Suivi de livraison d'une commande payée : ticket, étapes, et possibilité d'annuler (tant que le livreur n'a pas pris le colis).
 * `events[].code` : TICKET_ISSUED, PREPARING, PICKED_UP, DELIVERED, CANCEL_REQUESTED, CANCELLED ; `detail` porte le motif d'une annulation.
 */
public record ShipmentResponse(String ticketNumber, String carrier, String status, boolean canCancel, OffsetDateTime issuedAt, OffsetDateTime pickedUpAt,
                               OffsetDateTime deliveredAt, OffsetDateTime cancelRequestedAt, OffsetDateTime cancelledAt, String cancelReasonCode,
                               String cancelReasonText, List<TrackingEvent> events) {
    public record TrackingEvent(String code, OffsetDateTime at, String detail) {}
}
