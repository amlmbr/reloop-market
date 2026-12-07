package com.reloop.stock.dto;

import java.util.LinkedHashMap;
import java.util.Map;
import com.reloop.common.dto.Link;
import com.reloop.common.dto.Linked;

import java.time.OffsetDateTime;
import java.util.List;
import java.util.UUID;

/** Fiche détaillée d'un exemplaire : contrôles qualité et historique. */
public record UnitDetailResponse(UUID id, int productId, long warehouseId, String serialNumber, String status, String grade, String origin,
                             UUID reservationId, String installedOn, OffsetDateTime receivedAt, OffsetDateTime certifiedAt, OffsetDateTime installedAt,
                             List<QualityCheckResponse> qualityChecks, List<UnitEventResponse> history) implements Linked {
    @Override
    public Map<String, Link> links() {
        Map<String, Link> links = new LinkedHashMap<>();
        String self = "/v1/inventory/units/" + id;
        links.put("self", Link.get(self));
        if (status.equals("PENDING_QC") || status.equals("IN_STOCK")) links.put("quality-check", Link.post(self + "/quality-checks"));
        if (status.equals("IN_STOCK")) links.put("reserve", Link.post(self + "/reserve"));
        if (status.equals("RESERVED")) links.put("release", Link.post(self + "/release"));
        if (status.equals("RESERVED")) links.put("install", Link.post(self + "/install"));
        return links;
    }
}
