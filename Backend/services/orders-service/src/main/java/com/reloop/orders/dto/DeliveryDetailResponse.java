package com.reloop.orders.dto;

import java.time.OffsetDateTime;
import java.util.List;

/** Détail d'une livraison : lignes et quantités, historique complet des événements, incidents, preuve de livraison et retour. */
public record DeliveryDetailResponse(DeliveryResponse delivery, String addressLine, boolean canCancel, String deliveredTo, String proofNote, String returnQc, String returnNote,
                                     List<Line> lines, List<Event> events, List<Incident> incidents) {
    public record Line(long orderItemId, String productSku, String productName, int quantity, int deliveredQuantity) {}

    public record Event(long id, String type, String fromStatus, String toStatus, String actor, String actorRole, Long courierId, String reason, OffsetDateTime occurredAt) {}

    public record Incident(long id, String kind, String note, String reportedBy, OffsetDateTime createdAt) {}
}
