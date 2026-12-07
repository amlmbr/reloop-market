package com.reloop.orders.dto;

import java.util.List;
import java.util.UUID;

/** État de la saga de la commande (étapes, reprise planifiée, dernier incident). */
public record SagaResponse(String state, String nextAction, String lastError, int attempts, UUID reservationId, UUID paymentId, List<String> steps) {}
