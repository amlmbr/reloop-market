package com.reloop.orders.config;

import org.springframework.boot.context.properties.ConfigurationProperties;

/** Adresses des services appelés par la Saga, jeton technique (client credentials Keycloak) et délais réseau (reloop.downstream.*). */
@ConfigurationProperties("reloop.downstream")
public record DownstreamProperties(String catalogUrl, String inventoryUrl, String paymentUrl, String tokenUrl, String clientId,
                                   String clientSecret, int connectTimeoutMs, int readTimeoutMs) {}
