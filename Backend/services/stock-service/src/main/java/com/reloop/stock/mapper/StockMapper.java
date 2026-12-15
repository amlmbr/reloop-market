package com.reloop.stock.mapper;

import com.reloop.stock.dto.MovementResponse;
import com.reloop.stock.dto.StockLineResponse;
import com.reloop.stock.dto.WarehouseResponse;
import com.reloop.stock.entity.StockAvailability;
import com.reloop.stock.entity.StockMovement;
import com.reloop.stock.entity.WarehouseOccupancy;

/** Entités de lecture (vues et journal) -> objets d'API. */
public final class StockMapper {
    private StockMapper() {}

    public static StockLineResponse toLine(StockAvailability a) {
        return new StockLineResponse(a.getProductId(), a.getWarehouseId(), a.getQuantityOnHand(), a.getQuantityReserved(), a.getQuantityAvailable(),
                a.getReorderThreshold(), a.isLow());
    }

    public static WarehouseResponse toWarehouse(WarehouseOccupancy w) {
        return new WarehouseResponse(w.getWarehouseId(), w.getCode(), w.getName(), w.getCapacityUnits(), w.getUsedUnits(), w.getReservedUnits(),
                w.getFillRatePct().doubleValue(), w.getStatus());
    }

    public static MovementResponse toMovement(StockMovement m) {
        return new MovementResponse(m.getId(), m.getProductId(), m.getWarehouseId(), m.getMovementType(), m.getQuantityDelta(), m.getReservedDelta(),
                m.getReservationId(), m.getReference(), m.getOccurredAt());
    }
}
