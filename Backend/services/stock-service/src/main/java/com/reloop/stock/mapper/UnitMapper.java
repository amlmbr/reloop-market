package com.reloop.stock.mapper;

import java.util.List;

import com.reloop.stock.dto.QualityCheckResponse;
import com.reloop.stock.dto.UnitDetailResponse;
import com.reloop.stock.dto.UnitEventResponse;
import com.reloop.stock.dto.UnitResponse;

/** Exemplaire + contrôles + historique -> fiche détaillée. */
public final class UnitMapper {
    private UnitMapper() {}

    public static UnitDetailResponse toDetail(UnitResponse u, List<QualityCheckResponse> checks, List<UnitEventResponse> history) {
        return new UnitDetailResponse(u.id(), u.productId(), u.warehouseId(), u.serialNumber(), u.status(), u.grade(), u.origin(), u.reservationId(),
                u.installedOn(), u.receivedAt(), u.certifiedAt(), u.installedAt(), checks, history);
    }
}
