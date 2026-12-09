package com.reloop.orders.dto;

import java.util.LinkedHashMap;
import java.util.Map;
import com.reloop.common.dto.Link;
import com.reloop.common.dto.Linked;

import java.time.OffsetDateTime;

/** Commande (vue résumée). */
public record OrderResponse(long id, long customerId, String status, long totalCents, String currency, OffsetDateTime createdAt, OffsetDateTime updatedAt,
                            String ticketNumber) implements Linked {
    @Override
    public Map<String, Link> links() {
        Map<String, Link> links = new LinkedHashMap<>();
        links.put("self", Link.get("/v1/orders/" + id));
        links.put("collection", Link.get("/v1/orders"));
        if (status.equals("PAID") || status.equals("PREPARING") || status.equals("SHIPPED")) links.put("transition", Link.post("/v1/orders/" + id + "/transitions"));
        if (status.equals("PAID") || status.equals("PREPARING")) links.put("cancel", Link.post("/v1/orders/" + id + "/cancel"));
        return links;
    }
}
