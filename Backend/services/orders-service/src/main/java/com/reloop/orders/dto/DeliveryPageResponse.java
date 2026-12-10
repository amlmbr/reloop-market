package com.reloop.orders.dto;

import java.util.List;
import java.util.Map;

/** Page de livraisons avec les compteurs réels par état (sur l'ensemble, pas seulement la page). */
public record DeliveryPageResponse(List<DeliveryResponse> items, long total, int page, int pageSize, Map<String, Long> counters) {}
