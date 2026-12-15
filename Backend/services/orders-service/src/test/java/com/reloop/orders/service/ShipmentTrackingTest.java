package com.reloop.orders.service;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertFalse;
import static org.junit.jupiter.api.Assertions.assertTrue;

import java.time.Instant;
import java.time.OffsetDateTime;
import java.util.List;
import java.util.Random;
import java.util.regex.Pattern;

import com.reloop.orders.dto.OrderHistoryResponse;
import com.reloop.orders.repository.ShipmentSummary;
import org.junit.jupiter.api.Test;

/** Ticket de livraison, droit d'annuler et étapes du suivi : fonctions pures, sans base. */
class ShipmentTrackingTest {
    private static final OffsetDateTime T0 = OffsetDateTime.parse("2026-12-09T09:00:00Z");

    private static ShipmentSummary shipment(String status, OffsetDateTime pickedUp, OffsetDateTime requested) {
        return new ShipmentSummary() {
            public long getOrderId() { return 1; }
            public String getTicketNumber() { return "LIV-20261209-ABC234"; }
            public String getCarrier() { return "Transporteur simulé"; }
            public String getStatus() { return status; }
            public OffsetDateTime getIssuedAt() { return T0; }
            public OffsetDateTime getPickedUpAt() { return pickedUp; }
            public OffsetDateTime getDeliveredAt() { return null; }
            public String getCancelReasonCode() { return requested == null ? null : "CHANGED_MIND"; }
            public String getCancelReasonText() { return null; }
            public String getCancelRequestedBy() { return null; }
            public OffsetDateTime getCancelRequestedAt() { return requested; }
            public OffsetDateTime getCancelledAt() { return null; }
        };
    }

    @Test
    void ticketNumbersHaveTheDocumentedFormatAndAvoidAmbiguousCharacters() {
        Pattern format = Pattern.compile("LIV-20261209-[A-HJKMNP-Z2-9]{6}");
        Random random = new Random(7);
        for (int i = 0; i < 200; i++) assertTrue(format.matcher(TicketNumbers.next(Instant.parse("2026-12-09T23:59:59Z"), random)).matches());
        assertEquals("LIV-20270101-", TicketNumbers.next(Instant.parse("2027-01-01T00:00:00Z"), random).substring(0, 13));
    }

    @Test
    void cancellingIsOpenOnlyAfterPaymentAndBeforeTheCourierTakesTheParcel() {
        assertTrue(ShipmentTracking.canCancel("PAID", shipment("TICKET_ISSUED", null, null)));
        assertTrue(ShipmentTracking.canCancel("PREPARING", shipment("TICKET_ISSUED", null, null)));
        assertFalse(ShipmentTracking.canCancel("SHIPPED", shipment("PICKED_UP", T0, null)));
        assertFalse(ShipmentTracking.canCancel("DELIVERED", shipment("DELIVERED", T0, null)));
        assertFalse(ShipmentTracking.canCancel("PAYMENT_PENDING", shipment("TICKET_ISSUED", null, null)));
        assertFalse(ShipmentTracking.canCancel("CANCELLING", shipment("TICKET_ISSUED", null, T0)));      // déjà demandée
    }

    @Test
    void trackingListsTheStepsInOrderWithTheReasonOfACancellation() {
        var history = List.of(new OrderHistoryResponse("PAID", "PREPARING", T0.plusMinutes(5)));
        var view = ShipmentTracking.view("PREPARING", shipment("TICKET_ISSUED", null, null), history);
        assertEquals(List.of("TICKET_ISSUED", "PREPARING"), view.events().stream().map(e -> e.code()).toList());
        assertTrue(view.canCancel());
        assertEquals("LIV-20261209-ABC234", view.events().get(0).detail());

        var cancelled = ShipmentTracking.view("CANCELLING", shipment("TICKET_ISSUED", null, T0.plusMinutes(8)), history);
        assertEquals(List.of("TICKET_ISSUED", "PREPARING", "CANCEL_REQUESTED"), cancelled.events().stream().map(e -> e.code()).toList());
        assertEquals("CHANGED_MIND", cancelled.events().get(2).detail());
        assertFalse(cancelled.canCancel());
    }
}
