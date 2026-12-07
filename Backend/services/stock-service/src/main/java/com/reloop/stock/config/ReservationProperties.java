package com.reloop.stock.config;

import java.time.Duration;

import org.springframework.boot.context.properties.ConfigurationProperties;

/** Réglages des réservations (reloop.reservation.*) : durée de vie d'une réservation et période du balayeur d'expiration. */
@ConfigurationProperties("reloop.reservation")
public record ReservationProperties(Duration ttl, long sweepDelayMs) {}
