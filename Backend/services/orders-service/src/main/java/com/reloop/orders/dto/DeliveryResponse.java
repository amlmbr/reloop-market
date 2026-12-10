package com.reloop.orders.dto;

import java.time.OffsetDateTime;

/** Livraison (liste du back-office et espace livreur). Le nom du client et l'adresse ne sortent que pour le personnel et le livreur affecté. */
public record DeliveryResponse(long id, long orderId, String ticketNumber, String status, String orderStatus, Long courierId, String courierName, String customerName,
                               String city, String postalCode, String zone, int totalQuantity, int attempts, OffsetDateTime issuedAt, OffsetDateTime readyAt,
                               OffsetDateTime assignedAt, OffsetDateTime pickedUpAt, OffsetDateTime inDeliveryAt, OffsetDateTime deliveredAt, long version) {}
