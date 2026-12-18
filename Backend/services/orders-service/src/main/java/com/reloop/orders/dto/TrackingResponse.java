package com.reloop.orders.dto;

import java.time.OffsetDateTime;

/** Suivi d'une livraison sur carte. `position` n'est rendue que pendant que le colis est chez le livreur ; `destination` est le centre de la ville (approximatif, aucune géolocalisation d'adresse). */
public record TrackingResponse(long orderId, String deliveryState, String courierName, Destination destination, Position position) {
    public record Destination(String city, double latitude, double longitude, boolean approximate) {}

    public record Position(double latitude, double longitude, Integer accuracyM, boolean simulated, OffsetDateTime recordedAt) {}
}
