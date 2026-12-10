package com.reloop.orders.service;

import java.util.ArrayList;
import java.util.Comparator;
import java.util.List;

import com.reloop.orders.dto.OrderHistoryResponse;
import com.reloop.orders.dto.ShipmentResponse;
import com.reloop.orders.dto.ShipmentResponse.TrackingEvent;
import com.reloop.orders.entity.Shipment;

/** Vue de suivi d'un envoi : étapes datées et droit d'annuler. Fonction pure, testée sans base. */
public final class ShipmentTracking {
    private ShipmentTracking() {}

    /** Annulation possible : commande payée (PAID) ou en préparation, colis pas encore pris par le livreur, aucune annulation déjà demandée. */
    public static boolean canCancel(String orderStatus, Shipment s) {
        return ("PAID".equals(orderStatus) || "PREPARING".equals(orderStatus)) && DeliveryStateMachine.cancellable(s.status()) && s.cancelRequestedAt() == null;
    }

    public static ShipmentResponse view(String orderStatus, Shipment s, List<OrderHistoryResponse> history) {
        return view(orderStatus, s, history, List.of());
    }

    /** `extra` : étapes de livraison vues par le client (prête, affectée sans nom de livreur, en livraison, tentative échouée avec son type, retour). */
    public static ShipmentResponse view(String orderStatus, Shipment s, List<OrderHistoryResponse> history, List<TrackingEvent> extra) {
        List<TrackingEvent> events = new ArrayList<>(extra);
        events.add(new TrackingEvent("TICKET_ISSUED", s.issuedAt(), s.ticketNumber()));
        history.stream().filter(h -> "PREPARING".equals(h.toStatus())).findFirst().ifPresent(h -> events.add(new TrackingEvent("PREPARING", h.changedAt(), null)));
        if (s.pickedUpAt() != null) events.add(new TrackingEvent("PICKED_UP", s.pickedUpAt(), s.carrier()));
        if (s.deliveredAt() != null) events.add(new TrackingEvent("DELIVERED", s.deliveredAt(), null));
        if (s.cancelRequestedAt() != null) events.add(new TrackingEvent("CANCEL_REQUESTED", s.cancelRequestedAt(), s.cancelReasonCode()));
        if (s.cancelledAt() != null) events.add(new TrackingEvent("CANCELLED", s.cancelledAt(), s.cancelReasonCode()));
        events.sort(Comparator.comparing(TrackingEvent::at, Comparator.nullsLast(Comparator.naturalOrder())));
        return new ShipmentResponse(s.ticketNumber(), s.carrier(), s.status(), canCancel(orderStatus, s), s.issuedAt(), s.pickedUpAt(), s.deliveredAt(),
                s.cancelRequestedAt(), s.cancelledAt(), s.cancelReasonCode(), s.cancelReasonText(), events);
    }
}
