package com.reloop.orders.service;

import java.util.Map;
import java.util.Set;

/**
 * Machine à états de la livraison (fonction pure, testée sans base). Le SERVEUR contrôle toutes les transitions ; la base les borne aussi (CHECK sur shipments.status).
 *
 * <pre>
 * TICKET_ISSUED (à préparer) -> READY -> ASSIGNED -> PICKED_UP -> IN_DELIVERY -> DELIVERED
 *                                  ^         |                       |
 *                                  +---------+ (désaffectation)      +-> FAILED_ATTEMPT -> IN_DELIVERY (nouvelle tentative, 3 au plus)
 *                                                                                      \-> RETURNING -> RETURNED (réception et contrôle effectifs)
 * annulation : TICKET_ISSUED | READY | ASSIGNED -> CANCELLED (jamais après la prise en charge)
 * </pre>
 * TICKET_ISSUED -> PICKED_UP et READY -> PICKED_UP existent pour l'expédition directe par la logistique (chemin historique, sans livreur).
 */
public final class DeliveryStateMachine {
    private DeliveryStateMachine() {}

    public static final int MAX_ATTEMPTS = 3;

    /** Tous les états d'une livraison, dans l'ordre d'affichage des compteurs (tous présents, même à zéro). */
    public static final java.util.List<String> STATES = java.util.List.of("TICKET_ISSUED", "READY", "ASSIGNED", "PICKED_UP", "IN_DELIVERY", "DELIVERED", "FAILED_ATTEMPT", "RETURNING", "RETURNED", "CANCELLED");

    private static final Map<String, Set<String>> NEXT = Map.of(
            "TICKET_ISSUED", Set.of("READY", "PICKED_UP", "CANCELLED"),
            "READY", Set.of("ASSIGNED", "PICKED_UP", "CANCELLED"),
            "ASSIGNED", Set.of("READY", "PICKED_UP", "CANCELLED"),
            "PICKED_UP", Set.of("IN_DELIVERY", "RETURNING"),
            "IN_DELIVERY", Set.of("DELIVERED", "FAILED_ATTEMPT"),
            "FAILED_ATTEMPT", Set.of("IN_DELIVERY", "RETURNING"),
            "RETURNING", Set.of("RETURNED"),
            "DELIVERED", Set.of(),
            "RETURNED", Set.of(),
            "CANCELLED", Set.of());

    public static boolean canTransition(String from, String to) {
        return NEXT.getOrDefault(from, Set.of()).contains(to);
    }

    public static boolean isKnown(String status) {
        return NEXT.containsKey(status);
    }

    /** Annulation possible tant que le livreur n'a pas pris le colis. */
    public static boolean cancellable(String status) {
        return "TICKET_ISSUED".equals(status) || "READY".equals(status) || "ASSIGNED".equals(status);
    }

    /** États qui occupent la capacité d'un livreur (missions en cours). */
    public static boolean countsAsLoad(String status) {
        return "ASSIGNED".equals(status) || "PICKED_UP".equals(status) || "IN_DELIVERY".equals(status) || "FAILED_ATTEMPT".equals(status);
    }

    /** États terminaux : plus aucune action. */
    public static boolean terminal(String status) {
        return "DELIVERED".equals(status) || "RETURNED".equals(status) || "CANCELLED".equals(status);
    }

    /** Une nouvelle tentative n'est permise que si le plafond n'est pas atteint. */
    public static boolean retryAllowed(int attemptsMade) {
        return attemptsMade < MAX_ATTEMPTS;
    }
}
