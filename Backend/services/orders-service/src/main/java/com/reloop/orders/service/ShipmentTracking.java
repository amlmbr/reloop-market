package com.reloop.orders.service;

import java.util.ArrayList;
import java.util.Comparator;
import java.util.List;

import com.reloop.orders.dto.OrderHistoryResponse;
import com.reloop.orders.dto.ShipmentResponse;
import com.reloop.orders.dto.ShipmentResponse.TrackingEvent;
import com.reloop.orders.repository.ShipmentSummary;

/** Vue de suivi d'un envoi : étapes datées et droit d'annuler. Fonction pure, testée sans base. */
public final class ShipmentTracking {
    private ShipmentTracking() {}

    /** Annulation possible : commande payée (PAID) ou en préparation, colis pas encore pris par le livreur, aucune annulation déjà demandée. */
    public static boolean canCancel(String orderStatus, ShipmentSummary s) {
        return ("PAID".equals(orderStatus) || "PREPARING".equals(orderStatus)) && DeliveryStateMachine.cancellable(s.getStatus()) && s.getCancelRequestedAt() == null;
    }

    public static ShipmentResponse view(String orderStatus, ShipmentSummary s, List<OrderHistoryResponse> history) {
        return view(orderStatus, s, history, List.of());
    }

    /** `extra` : étapes de livraison vues par le client (prête, affectée sans nom de livreur, en livraison, tentative échouée avec son type, retour). */
    public static ShipmentResponse view(String orderStatus, ShipmentSummary s, List<OrderHistoryResponse> history, List<TrackingEvent> extra) {
        List<TrackingEvent> events = new ArrayList<>(extra);
        events.add(new TrackingEvent("TICKET_ISSUED", s.getIssuedAt(), s.getTicketNumber()));
        history.stream().filter(h -> "PREPARING".equals(h.toStatus())).findFirst().ifPresent(h -> events.add(new TrackingEvent("PREPARING", h.changedAt(), null)));
        if (s.getPickedUpAt() != null) events.add(new TrackingEvent("PICKED_UP", s.getPickedUpAt(), s.getCarrier()));
        if (s.getDeliveredAt() != null) events.add(new TrackingEvent("DELIVERED", s.getDeliveredAt(), null));
        if (s.getCancelRequestedAt() != null) events.add(new TrackingEvent("CANCEL_REQUESTED", s.getCancelRequestedAt(), s.getCancelReasonCode()));
        if (s.getCancelledAt() != null) events.add(new TrackingEvent("CANCELLED", s.getCancelledAt(), s.getCancelReasonCode()));
        events.sort(Comparator.comparing(TrackingEvent::at, Comparator.nullsLast(Comparator.naturalOrder())));
        return new ShipmentResponse(s.getTicketNumber(), s.getCarrier(), s.getStatus(), canCancel(orderStatus, s), s.getIssuedAt(), s.getPickedUpAt(), s.getDeliveredAt(),
                s.getCancelRequestedAt(), s.getCancelledAt(), s.getCancelReasonCode(), s.getCancelReasonText(), events);
    }
}
