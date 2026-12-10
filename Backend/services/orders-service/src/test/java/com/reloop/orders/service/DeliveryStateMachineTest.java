package com.reloop.orders.service;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertFalse;
import static org.junit.jupiter.api.Assertions.assertNotNull;
import static org.junit.jupiter.api.Assertions.assertNull;
import static org.junit.jupiter.api.Assertions.assertTrue;

import java.util.List;

import org.junit.jupiter.api.Test;

/** Machine à états de la livraison et proposition d'affectation : fonctions pures, sans base ni réseau (ADR-031). */
class DeliveryStateMachineTest {
    @Test
    void nominalPathIsAllowed() {
        String[] path = {"TICKET_ISSUED", "READY", "ASSIGNED", "PICKED_UP", "IN_DELIVERY", "DELIVERED"};
        for (int i = 0; i + 1 < path.length; i++) assertTrue(DeliveryStateMachine.canTransition(path[i], path[i + 1]), path[i] + " -> " + path[i + 1]);
    }

    @Test
    void shortcutsAreForbidden() {
        assertFalse(DeliveryStateMachine.canTransition("READY", "DELIVERED"));
        assertFalse(DeliveryStateMachine.canTransition("ASSIGNED", "DELIVERED"));
        assertFalse(DeliveryStateMachine.canTransition("PICKED_UP", "DELIVERED"));   // il faut passer par IN_DELIVERY
        assertFalse(DeliveryStateMachine.canTransition("PICKED_UP", "CANCELLED"));   // pas d'annulation après la prise en charge
        assertFalse(DeliveryStateMachine.canTransition("IN_DELIVERY", "CANCELLED"));
    }

    @Test
    void terminalStatesHaveNoExit() {
        for (String s : List.of("DELIVERED", "RETURNED", "CANCELLED")) {
            assertTrue(DeliveryStateMachine.terminal(s));
            for (String to : List.of("READY", "ASSIGNED", "PICKED_UP", "IN_DELIVERY", "DELIVERED", "FAILED_ATTEMPT", "RETURNING", "RETURNED", "CANCELLED"))
                assertFalse(DeliveryStateMachine.canTransition(s, to), s + " -> " + to);
        }
    }

    @Test
    void cancellationOnlyBeforePickup() {
        for (String s : List.of("TICKET_ISSUED", "READY", "ASSIGNED")) assertTrue(DeliveryStateMachine.cancellable(s), s);
        for (String s : List.of("PICKED_UP", "IN_DELIVERY", "FAILED_ATTEMPT", "RETURNING", "RETURNED", "DELIVERED", "CANCELLED")) assertFalse(DeliveryStateMachine.cancellable(s), s);
    }

    @Test
    void failedAttemptLeadsToRetryOrReturn() {
        assertTrue(DeliveryStateMachine.canTransition("FAILED_ATTEMPT", "IN_DELIVERY"));
        assertTrue(DeliveryStateMachine.canTransition("FAILED_ATTEMPT", "RETURNING"));
        assertTrue(DeliveryStateMachine.canTransition("RETURNING", "RETURNED"));
        assertTrue(DeliveryStateMachine.retryAllowed(2));
        assertFalse(DeliveryStateMachine.retryAllowed(DeliveryStateMachine.MAX_ATTEMPTS));
    }

    @Test
    void unassignmentGoesBackToReadyOnly() {
        assertTrue(DeliveryStateMachine.canTransition("ASSIGNED", "READY"));
        assertFalse(DeliveryStateMachine.canTransition("PICKED_UP", "READY"));
    }

    @Test
    void loadCountsOnlyActiveMissions() {
        assertTrue(DeliveryStateMachine.countsAsLoad("ASSIGNED"));
        assertTrue(DeliveryStateMachine.countsAsLoad("IN_DELIVERY"));
        assertFalse(DeliveryStateMachine.countsAsLoad("DELIVERED"));
        assertFalse(DeliveryStateMachine.countsAsLoad("RETURNED"));
        assertFalse(DeliveryStateMachine.countsAsLoad("READY"));
    }

    @Test
    void suggestionExcludesAndExplains() {
        var a = new CourierSuggestion.Candidate(1, "Alice", List.of("75", "92"), 3, 1, true, true);
        var b = new CourierSuggestion.Candidate(2, "Bruno", List.of("75"), 3, 0, true, false);      // non disponible
        var c = new CourierSuggestion.Candidate(3, "Chloé", List.of("69"), 3, 0, true, true);       // autre zone
        var d = new CourierSuggestion.Candidate(4, "David", List.of("75"), 2, 2, true, true);       // capacité atteinte
        var e = new CourierSuggestion.Candidate(5, "Eva", List.of("75"), 4, 1, false, true);        // inactive
        var f = new CourierSuggestion.Candidate(6, "Farid", List.of("75"), 4, 1, true, true);       // charge 0,25 < Alice 0,33
        var r = CourierSuggestion.propose("75", List.of(a, b, c, d, e, f));
        assertNotNull(r.best());
        assertEquals(6, r.best().courierId());
        assertEquals(List.of(6L, 1L), r.ranking().stream().map(CourierSuggestion.Ranked::courierId).toList());
        assertEquals(4, r.excluded().size());
        assertTrue(r.excluded().stream().anyMatch(s -> s.contains("Bruno") && s.contains("disponibilité")));
        assertTrue(r.excluded().stream().anyMatch(s -> s.contains("Chloé") && s.contains("zone 75")));
        assertTrue(r.excluded().stream().anyMatch(s -> s.contains("David") && s.contains("capacité")));
        assertTrue(r.excluded().stream().anyMatch(s -> s.contains("Eva") && s.contains("inactif")));
    }

    @Test
    void suggestionTieBreakIsStableAndEmptyWhenNobodyEligible() {
        var x = new CourierSuggestion.Candidate(9, "X", List.of("75"), 4, 1, true, true);
        var y = new CourierSuggestion.Candidate(7, "Y", List.of("75"), 4, 1, true, true);
        assertEquals(7, CourierSuggestion.propose("75", List.of(x, y)).best().courierId());           // égalité : plus petit identifiant
        assertNull(CourierSuggestion.propose("13", List.of(x, y)).best());
        assertEquals(2, CourierSuggestion.propose("13", List.of(x, y)).excluded().size());
    }

    @Test
    void unknownZoneAppliesNoZoneFilterAndSaysSo() {
        var x = new CourierSuggestion.Candidate(1, "X", List.of("75"), 4, 0, true, true);
        var r = CourierSuggestion.propose(null, List.of(x));
        assertNotNull(r.best());
        assertTrue(r.best().reasons().stream().anyMatch(s -> s.contains("filtre de zone non appliqué")));
    }
}
