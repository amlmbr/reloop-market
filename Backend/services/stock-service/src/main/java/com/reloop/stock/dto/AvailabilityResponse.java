package com.reloop.stock.dto;

/** Disponibilité agrégée d'une référence (tous entrepôts) : aucune donnée d'entrepôt n'est exposée aux clients. */
public record AvailabilityResponse(int productId, long quantityAvailable, String status) {}
