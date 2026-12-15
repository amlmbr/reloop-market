package com.reloop.orders.repository;

import java.time.OffsetDateTime;

/** Envoi d'une commande tel que le suivi client le lit (projection relue en base) : ticket, transporteur, état, dates et demande d'annulation. */
public interface ShipmentSummary {
    long getOrderId();
    String getTicketNumber();
    String getCarrier();
    String getStatus();
    OffsetDateTime getIssuedAt();
    OffsetDateTime getPickedUpAt();
    OffsetDateTime getDeliveredAt();
    String getCancelReasonCode();
    String getCancelReasonText();
    String getCancelRequestedBy();
    OffsetDateTime getCancelRequestedAt();
    OffsetDateTime getCancelledAt();
}
