package com.reloop.stock.mapper;

import java.util.List;
import java.util.Map;

import com.reloop.stock.dto.QualityCheckResponse;
import com.reloop.stock.dto.UnitDetailResponse;
import com.reloop.stock.dto.UnitEventResponse;
import com.reloop.stock.dto.UnitResponse;
import com.reloop.stock.entity.QualityCheck;
import com.reloop.stock.entity.Unit;
import com.reloop.stock.entity.UnitEvent;
import lombok.RequiredArgsConstructor;
import org.springframework.stereotype.Component;
import tools.jackson.databind.json.JsonMapper;

/** Exemplaire (entité), contrôles et historique -> objets d'API ; les colonnes jsonb (mesures, détail) sont des documents JSON lus ici. */
@Component
@RequiredArgsConstructor
public class UnitMapper {
    private final JsonMapper json;

    public UnitResponse toResponse(Unit u) {
        return new UnitResponse(u.getId(), u.getProductId(), u.getWarehouseId(), u.getSerialNumber(), u.getStatus(), u.getGrade(), u.getOrigin(), u.getReservationId(),
                u.getInstalledOn(), u.getReceivedAt(), u.getCertifiedAt(), u.getInstalledAt());
    }

    public QualityCheckResponse toResponse(QualityCheck c) {
        return new QualityCheckResponse(c.getId(), c.getCheckType(), c.getResult(), c.getGrade(), document(c.getMeasurements()), c.getNotes(), c.getInspector(), c.getCheckedAt());
    }

    public UnitEventResponse toResponse(UnitEvent e) {
        return new UnitEventResponse(e.getId(), e.getEventType(), e.getFromStatus(), e.getToStatus(), e.getActor(), document(e.getDetail()), e.getOccurredAt());
    }

    public UnitDetailResponse toDetail(UnitResponse u, List<QualityCheck> checks, List<UnitEvent> history) {
        return new UnitDetailResponse(u.id(), u.productId(), u.warehouseId(), u.serialNumber(), u.status(), u.grade(), u.origin(), u.reservationId(), u.installedOn(),
                u.receivedAt(), u.certifiedAt(), u.installedAt(), checks.stream().map(this::toResponse).toList(), history.stream().map(this::toResponse).toList());
    }

    @SuppressWarnings("unchecked")
    private Map<String, Object> document(String s) {
        if (s == null || s.isBlank()) return Map.of();
        return json.readValue(s, Map.class);
    }

    public String write(Map<String, Object> document) {
        return json.writeValueAsString(document == null ? Map.of() : document);
    }
}
