package com.reloop.orders.entity;

import java.time.OffsetDateTime;

/** Ligne de la table shipments (un envoi par commande payée). */
public record Shipment(long orderId, String ticketNumber, String carrier, String status, OffsetDateTime issuedAt, OffsetDateTime pickedUpAt,
                       OffsetDateTime deliveredAt, String cancelReasonCode, String cancelReasonText, String cancelRequestedBy,
                       OffsetDateTime cancelRequestedAt, OffsetDateTime cancelledAt) {}
