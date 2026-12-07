package com.reloop.stock.dto;

import java.util.LinkedHashMap;
import java.util.Map;
import com.reloop.common.dto.Link;
import com.reloop.common.dto.Linked;

/** Ligne de stock d'une référence dans un entrepôt (physique, réservé, disponible). */
public record StockLineResponse(int productId, long warehouseId, int quantityOnHand, int quantityReserved, int quantityAvailable,
                            int reorderThreshold, boolean isLow) implements Linked {
    @Override
    public Map<String, Link> links() {
        Map<String, Link> links = new LinkedHashMap<>();
        links.put("self", Link.get("/v1/inventory?product_id=" + productId + "&warehouse_id=" + warehouseId));
        links.put("adjust", Link.put("/v1/inventory/" + productId));
        return links;
    }
}
