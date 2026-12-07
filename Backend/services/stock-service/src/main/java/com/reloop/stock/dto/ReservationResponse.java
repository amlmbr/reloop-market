package com.reloop.stock.dto;

import java.util.LinkedHashMap;
import java.util.Map;
import com.reloop.common.dto.Link;
import com.reloop.common.dto.Linked;

import java.time.OffsetDateTime;
import java.util.List;
import java.util.UUID;

/** Une réservation appartient soit à une commande (orderId), soit à une réparation (repairId) : exactement l'un des deux. */
public record ReservationResponse(UUID id, Long orderId, UUID repairId, String status, OffsetDateTime expiresAt, List<ReservationItemResponse> items) implements Linked {
    @Override
    public Map<String, Link> links() {
        Map<String, Link> links = new LinkedHashMap<>();
        String self = "/v1/inventory/reservations/" + id;
        links.put("self", Link.get(self));
        if (status.equals("ACTIVE")) links.put("confirm", Link.post(self + "/confirm"));
        if (status.equals("ACTIVE") || status.equals("CONFIRMED")) links.put("release", Link.post(self + "/release"));
        if (status.equals("CONFIRMED")) links.put("consume", Link.post(self + "/consume"));
        return links;
    }
}
