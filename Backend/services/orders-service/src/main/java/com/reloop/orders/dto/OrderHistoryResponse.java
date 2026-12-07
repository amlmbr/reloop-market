package com.reloop.orders.dto;

import java.time.OffsetDateTime;

/** Entrée de l'historique des statuts d'une commande. */
public record OrderHistoryResponse(String fromStatus, String toStatus, OffsetDateTime changedAt) {}
