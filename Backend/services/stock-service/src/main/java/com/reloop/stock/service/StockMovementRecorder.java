package com.reloop.stock.service;

import java.util.LinkedHashMap;
import java.util.Map;
import java.util.UUID;

import com.reloop.common.config.CorrelationFilter;
import com.reloop.common.event.OutboxWriter;
import com.reloop.stock.entity.StockMovement;
import com.reloop.stock.repository.StockMovementRepository;
import com.reloop.stock.repository.WarehouseOccupancyRepository;
import lombok.RequiredArgsConstructor;
import org.slf4j.MDC;
import org.springframework.stereotype.Component;
import org.springframework.transaction.annotation.Propagation;
import org.springframework.transaction.annotation.Transactional;

/**
 * Journal des mouvements : écrit le mouvement ET son événement d'outbox DANS la transaction de l'appelant (MANDATORY : jamais hors transaction métier, sinon un
 * mouvement pourrait exister sans l'événement ou l'inverse). Les mouvements sont des DELTAS.
 */
@Component
@RequiredArgsConstructor
public class StockMovementRecorder {
    private final StockMovementRepository movements;
    private final WarehouseOccupancyRepository warehouses;
    private final OutboxWriter outbox;

    @Transactional(propagation = Propagation.MANDATORY)
    public void record(int productId, long warehouseId, String type, int quantityDelta, int reservedDelta, UUID reservationId, String reference) {
        movements.save(new StockMovement(productId, warehouseId, type, quantityDelta, reservedDelta, reservationId, reference, MDC.get(CorrelationFilter.MDC_KEY)));
        Map<String, Object> payload = new LinkedHashMap<>();
        payload.put("movement_type", type);
        payload.put("product_id", productId);
        payload.put("warehouse_id", warehouseId);
        payload.put("quantity_delta", quantityDelta);
        payload.put("reserved_delta", reservedDelta);
        // État de l'entrepôt APRÈS le mouvement (même transaction) : le pipeline en tire l'alerte de saturation sans lire la base d'un autre service ni la recalculer à partir d'un historique incomplet.
        warehouses.occupancy(warehouseId).ifPresent(o -> {
            payload.put("warehouse_capacity_units", o.getCapacityUnits());
            payload.put("warehouse_used_units", o.getUsedUnits());
        });
        outbox.write("stock.movement", "stock", productId + ":" + warehouseId, payload);
    }
}
