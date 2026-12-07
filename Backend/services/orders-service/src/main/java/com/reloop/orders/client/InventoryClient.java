package com.reloop.orders.client;

import java.util.List;
import java.util.Map;
import java.util.UUID;

import org.springframework.http.HttpMethod;
import org.springframework.stereotype.Component;

/** Client de stock-service : réservation, confirmation, libération (compensation) et consommation (expédition). Toutes les écritures sont idempotentes. */
@Component
public class InventoryClient {
    private final ResilientHttpClient http;
    private final ServiceTokenProvider tokens;

    public InventoryClient(ResilientHttpClient http, ServiceTokenProvider tokens) {
        this.http = http;
        this.tokens = tokens;
    }

    public DownstreamResponse reserve(long orderId, List<Map<String, Object>> items, String idemKey, String onBehalfOf) {
        return http.call("inventory", true, HttpMethod.POST, http.props().inventoryUrl() + "/v1/inventory/reservations",
                tokens.headers(onBehalfOf, idemKey), Map.of("order_id", orderId, "items", items));
    }

    public DownstreamResponse confirm(UUID reservationId) {
        return http.call("inventory", true, HttpMethod.POST, http.props().inventoryUrl() + "/v1/inventory/reservations/" + reservationId + "/confirm", tokens.headers(null, null), null);
    }

    public DownstreamResponse release(UUID reservationId, String reason) {
        return http.call("inventory", true, HttpMethod.POST, http.props().inventoryUrl() + "/v1/inventory/reservations/" + reservationId + "/release",
                tokens.headers(null, null), Map.of("reason", reason));
    }

    public DownstreamResponse consume(UUID reservationId) {
        return http.call("inventory", true, HttpMethod.POST, http.props().inventoryUrl() + "/v1/inventory/reservations/" + reservationId + "/consume", tokens.headers(null, null), null);
    }
}
