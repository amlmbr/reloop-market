package com.reloop.orders.entity;

import java.util.List;
import java.util.UUID;

/**
 * Ligne de saga_instances jointe à la commande (montant, client). `version` sert au verrouillage optimiste : une mise à jour
 * qui ne trouve plus la version lue signifie qu'un autre exécutant a fait avancer la saga.
 */
public record SagaInstance(UUID id, long orderId, String state, List<String> steps, UUID reservationId, UUID paymentId,
                           int attempts, long customerId, long totalCents, String currency, long version) {}
