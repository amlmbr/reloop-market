package com.reloop.orders.service;

import java.util.List;
import java.util.UUID;

/**
 * Photographie d'une saga au moment où un exécutant la lit : état, étapes terminées, références externes (réservation, paiement), montant et client de la commande.
 * `version` est celle que lira le compare-and-set de l'écriture : si elle a changé, un autre exécutant a fait avancer la saga et celui-ci s'arrête.
 */
public record SagaState(UUID id, long orderId, String state, List<String> steps, UUID reservationId, UUID paymentId, int attempts, long customerId, long totalCents,
                        String currency, long version) {}
