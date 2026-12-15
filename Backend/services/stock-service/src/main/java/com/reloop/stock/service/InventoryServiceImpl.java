package com.reloop.stock.service;

import java.sql.SQLException;
import java.time.OffsetDateTime;
import java.util.ArrayList;
import java.util.Comparator;
import java.util.HashSet;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;
import java.util.UUID;
import java.util.stream.Collectors;

import com.reloop.common.event.OutboxWriter;
import com.reloop.common.exception.ApiException;
import com.reloop.stock.config.ReservationProperties;
import com.reloop.stock.dto.AvailabilityResponse;
import com.reloop.stock.dto.MovementPageResponse;
import com.reloop.stock.dto.MovementResponse;
import com.reloop.stock.dto.ReceiptRequest;
import com.reloop.stock.dto.ReservationItemResponse;
import com.reloop.stock.dto.ReservationLineRequest;
import com.reloop.stock.dto.ReservationResponse;
import com.reloop.stock.dto.ReserveRequest;
import com.reloop.stock.dto.StockAdjustmentRequest;
import com.reloop.stock.dto.StockLineResponse;
import com.reloop.stock.dto.StockPageResponse;
import com.reloop.stock.dto.WarehouseResponse;
import com.reloop.stock.entity.Reservation;
import com.reloop.stock.entity.StockAvailability;
import com.reloop.stock.entity.StockMovement;
import com.reloop.stock.mapper.ReservationMapper;
import com.reloop.stock.mapper.StockMapper;
import com.reloop.stock.repository.ReservationHead;
import com.reloop.stock.repository.ReservationItemRepository;
import com.reloop.stock.repository.ReservationRepository;
import com.reloop.stock.repository.StockAvailabilityRepository;
import com.reloop.stock.repository.StockLevelRepository;
import com.reloop.stock.repository.StockMovementRepository;
import com.reloop.stock.repository.WarehouseOccupancyRepository;
import lombok.RequiredArgsConstructor;
import lombok.extern.slf4j.Slf4j;
import org.springframework.dao.DataIntegrityViolationException;
import org.springframework.data.domain.Page;
import org.springframework.data.domain.PageRequest;
import org.springframework.data.domain.Sort;
import org.springframework.data.jpa.domain.Specification;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Transactional;

/**
 * Règles du stock. Garanties : (1) une réservation ne peut pas dépasser le disponible (lignes verrouillées FOR UPDATE, UPDATE conditionnel au disponible, CHECK en
 * base) ; (2) la libération/consommation ne s'applique qu'une fois (UPDATE conditionnel au statut : seul le gagnant décrémente) ; (3) chaque changement écrit un
 * mouvement et un événement d'outbox dans la même transaction. @Transactional ne protège que CETTE transaction locale : les compensations entre services (saga) sont
 * dans orders-service.
 */
@Slf4j
@Service
@RequiredArgsConstructor
public class InventoryServiceImpl implements InventoryService {
    private final StockLevelRepository stock;
    private final StockAvailabilityRepository availabilities;
    private final WarehouseOccupancyRepository warehouses;
    private final StockMovementRepository movements;
    private final ReservationRepository reservations;
    private final ReservationItemRepository items;
    private final StockMovementRecorder recorder;
    private final OutboxWriter outbox;
    private final ReservationProperties props;

    // ---- lecture ---------------------------------------------------------------------------------------------
    @Override
    @Transactional(readOnly = true)
    public List<WarehouseResponse> warehouses() {
        return warehouses.findAllByOrderByWarehouseIdAsc().stream().map(StockMapper::toWarehouse).toList();
    }

    @Override
    @Transactional(readOnly = true)
    public StockPageResponse stock(Integer productId, Long warehouseId, boolean lowOnly, int page, int pageSize) {
        Specification<StockAvailability> spec = Specification.<StockAvailability>unrestricted()
                .and((r, q, cb) -> productId == null ? null : cb.equal(r.get("productId"), productId))
                .and((r, q, cb) -> warehouseId == null ? null : cb.equal(r.get("warehouseId"), warehouseId))
                .and((r, q, cb) -> lowOnly ? cb.isTrue(r.get("low")) : null);
        Page<StockAvailability> result = availabilities.findAll(spec, PageRequest.of(page - 1, pageSize, Sort.by("productId", "warehouseId")));
        return new StockPageResponse(result.map(StockMapper::toLine).getContent(), result.getTotalElements(), page, pageSize);
    }

    @Override
    @Transactional(readOnly = true)
    public List<AvailabilityResponse> availability(List<Integer> productIds) {
        Map<Integer, Long> found = stock.availableByProduct(productIds).stream()
                .collect(Collectors.toMap(a -> a.getProductId(), a -> a.getAvailable()));
        return productIds.stream().map(id -> {
            long q = found.getOrDefault(id, 0L);
            return new AvailabilityResponse(id, q, q <= 0 ? "OUT_OF_STOCK" : q <= 5 ? "LOW" : "IN_STOCK");
        }).toList();
    }

    @Override
    @Transactional(readOnly = true)
    public MovementPageResponse movements(Integer productId, Long warehouseId, int page, int pageSize) {
        Specification<StockMovement> spec = Specification.<StockMovement>unrestricted()
                .and((r, q, cb) -> productId == null ? null : cb.equal(r.get("productId"), productId))
                .and((r, q, cb) -> warehouseId == null ? null : cb.equal(r.get("warehouseId"), warehouseId));
        Page<StockMovement> result = movements.findAll(spec, PageRequest.of(page - 1, pageSize, Sort.by(Sort.Order.desc("occurredAt"), Sort.Order.desc("id"))));
        return new MovementPageResponse(result.map(StockMapper::toMovement).getContent(), result.getTotalElements(), page, pageSize);
    }

    @Override
    @Transactional(readOnly = true)
    public List<MovementResponse> movementsAfter(OffsetDateTime afterAt, long afterId, OffsetDateTime until, String movementType, int limit) {
        List<StockMovement> chunk = movementType == null || movementType.isBlank()
                ? movements.streamAfter(afterAt, afterId, until, limit)
                : movements.streamAfterOfType(afterAt, afterId, until, movementType, limit);
        return chunk.stream().map(StockMapper::toMovement).toList();
    }

    @Override
    @Transactional(readOnly = true)
    public StockLineResponse stockLine(int productId, long warehouseId) {
        return availabilities.findLine(productId, warehouseId).orElseThrow(() -> new ApiException(404, "NOT_FOUND", "ligne de stock introuvable"));
    }

    @Override
    @Transactional(readOnly = true)
    public List<ReservationResponse> reservations(Long orderId, String status) {
        Specification<Reservation> spec = Specification.<Reservation>unrestricted()
                .and((r, q, cb) -> orderId == null ? null : cb.equal(r.get("orderId"), orderId))
                .and((r, q, cb) -> status == null ? null : cb.equal(r.get("status"), status));
        List<Reservation> found = reservations.findAll(spec, PageRequest.of(0, 200, Sort.by(Sort.Order.desc("createdAt")))).getContent();
        if (found.isEmpty()) return List.of();
        // Les lignes de TOUTES les réservations en une seule requête (pas une requête par réservation).
        Map<UUID, List<ReservationItemResponse>> byReservation = new LinkedHashMap<>();
        items.itemsOfAll(found.stream().map(Reservation::getId).toList()).forEach(i -> byReservation
                .computeIfAbsent(i.getReservationId(), k -> new ArrayList<>()).add(new ReservationItemResponse(i.getProductId(), i.getWarehouseId(), i.getQuantity())));
        return found.stream().map(r -> new ReservationResponse(r.getId(), r.getOrderId(), r.getRepairId(), r.getStatus(), r.getExpiresAt(),
                byReservation.getOrDefault(r.getId(), List.of()))).toList();
    }

    @Override
    @Transactional(readOnly = true)
    public ReservationResponse reservation(UUID id) {
        ReservationHead head = reservations.findHead(id).orElseThrow(() -> new ApiException(404, "NOT_FOUND", "réservation introuvable"));
        return ReservationMapper.toResponse(id, head, items.itemsOf(id));
    }

    // ---- réception / ajustement ----------------------------------------------------------------------------
    @Override
    @Transactional
    public StockLineResponse receive(ReceiptRequest in) {
        try {
            stock.upsertReceipt(in.productId(), in.warehouseId(), in.quantity());
        } catch (DataIntegrityViolationException e) {
            throw translate(e, "CAPACITY_EXCEEDED", "capacité de l'entrepôt dépassée");
        }
        recorder.record(in.productId(), in.warehouseId(), "RECEIPT", in.quantity(), 0, null, in.reference());
        return stockLine(in.productId(), in.warehouseId());
    }

    @Override
    @Transactional
    public StockLineResponse adjust(int productId, StockAdjustmentRequest in) {
        stockLine(productId, in.warehouseId()); // 404 si la ligne n'existe pas
        if (in.reorderThreshold() != null) {
            stock.setReorderThreshold(productId, in.warehouseId(), in.reorderThreshold());
        }
        if (in.quantityDelta() != null && in.quantityDelta() != 0) {
            try {
                stock.addQuantity(productId, in.warehouseId(), in.quantityDelta());
            } catch (DataIntegrityViolationException e) {
                throw translate(e, "INVALID_ADJUSTMENT", "ajustement refusé (stock négatif, inférieur au réservé, ou capacité dépassée)");
            }
            recorder.record(productId, in.warehouseId(), "ADJUSTMENT", in.quantityDelta(), 0, null, in.reason());
        }
        return stockLine(productId, in.warehouseId());
    }

    // ---- réservation -----------------------------------------------------------------------------------------
    @Override
    @Transactional
    public ReservationResponse reserve(ReserveRequest in, String idemKey) {
        if (new HashSet<>(in.items().stream().map(ReservationLineRequest::productId).toList()).size() != in.items().size()) {
            throw new ApiException(422, "VALIDATION_ERROR", "un produit ne doit apparaître qu'une fois");
        }
        Reservation head = Reservation.forOrder(in.orderId(), "order-" + in.orderId() + "-" + idemKey, OffsetDateTime.now().plus(props.ttl()));
        try {
            reservations.saveAndFlush(head);   // l'INSERT part ici : la violation d'unicité (une réservation retenue par commande) doit se produire dans ce bloc
        } catch (DataIntegrityViolationException e) {
            throw new ApiException(409, "RESERVATION_EXISTS", "une réservation retenue existe déjà pour cette commande");
        }
        // Ordre de verrouillage stable (produit puis entrepôt) : pas d'interblocage entre réservations concurrentes.
        List<ReservationLineRequest> lines = in.items().stream().sorted(Comparator.comparing(ReservationLineRequest::productId)).toList();
        List<Map<String, Object>> payloadItems = new ArrayList<>();
        for (ReservationLineRequest item : lines) {
            var rows = stock.lockAvailability(item.productId());
            long total = rows.stream().mapToLong(r -> r.getAvailable()).sum();
            if (total < item.quantity()) {
                throw new ApiException(409, "INSUFFICIENT_STOCK",
                        "stock insuffisant pour le produit " + item.productId() + " (demandé " + item.quantity() + ", disponible " + total + ")");
            }
            long remaining = item.quantity();
            for (var r : rows.stream().sorted((a, b) -> Long.compare(b.getAvailable(), a.getAvailable())).toList()) {
                long take = Math.min(r.getAvailable(), remaining);
                if (take <= 0) continue;
                int updated = stock.reserveQuantity(take, item.productId(), r.getWarehouseId());
                if (updated != 1) throw new ApiException(409, "INSUFFICIENT_STOCK", "stock modifié pendant la réservation");
                head.addItem(item.productId(), r.getWarehouseId(), take);
                recorder.record(item.productId(), r.getWarehouseId(), "RESERVE", 0, (int) take, head.getId(), "order-" + in.orderId());
                payloadItems.add(Map.of("product_id", item.productId(), "warehouse_id", r.getWarehouseId(), "quantity", take));
                remaining -= take;
            }
        }
        outbox.write("reservation.created", "reservation", head.getId().toString(),
                Map.of("reservation_id", head.getId().toString(), "order_id", in.orderId(), "items", payloadItems));
        reservations.flush();
        return reservation(head.getId());
    }

    @Override
    @Transactional
    public ReservationResponse confirm(UUID id) {
        if (reservations.confirm(id) == 1) return reservation(id);
        ReservationResponse r = reservation(id); // 404 si inconnue
        return switch (r.status()) {
            case "CONFIRMED", "CONSUMED" -> r; // rejeu idempotent
            case "ACTIVE" -> throw new ApiException(409, "RESERVATION_EXPIRED", "la réservation a expiré");
            default -> throw new ApiException(409, "RESERVATION_RELEASED", "la réservation a été libérée (" + r.status() + ")");
        };
    }

    @Override
    @Transactional
    public ReservationResponse release(UUID id, String reason) {
        if (reservations.release(id, reason == null ? "RELEASED" : reason) == 1) {
            releaseStock(id, "RELEASE");
            return reservation(id);
        }
        ReservationResponse r = reservation(id);
        if ("CONSUMED".equals(r.status())) throw new ApiException(409, "RESERVATION_CONSUMED", "déjà expédiée : non libérable");
        return r; // RELEASED / EXPIRED : rejeu sans effet, le stock n'est jamais libéré deux fois
    }

    @Override
    @Transactional
    public ReservationResponse consume(UUID id) {
        if (reservations.consume(id) == 1) {
            for (ReservationItemResponse it : items.itemsOf(id)) {
                stock.consume(it.quantity(), it.productId(), it.warehouseId());
                recorder.record(it.productId(), it.warehouseId(), "CONSUME", -it.quantity(), -it.quantity(), id, "shipment");
            }
            return reservation(id);
        }
        ReservationResponse r = reservation(id);
        if ("CONSUMED".equals(r.status())) return r;
        throw new ApiException(409, "RESERVATION_NOT_CONFIRMED", "seule une réservation confirmée peut être expédiée (" + r.status() + ")");
    }

    @Override
    @Transactional
    public int expireDue() {
        List<UUID> ids = reservations.expireDue();
        ids.forEach(i -> releaseStock(i, "RELEASE"));
        if (!ids.isEmpty()) log.info("réservations expirées libérées : {}", ids.size());
        return ids.size();
    }

    // ---- utilitaires -----------------------------------------------------------------------------------------
    private void releaseStock(UUID reservationId, String type) {
        for (ReservationItemResponse it : items.itemsOf(reservationId)) {
            stock.releaseReserved(it.quantity(), it.productId(), it.warehouseId());
            recorder.record(it.productId(), it.warehouseId(), type, 0, -it.quantity(), reservationId, "release");
        }
    }

    private ApiException translate(DataIntegrityViolationException e, String checkCode, String checkMessage) {
        Throwable c = e.getMostSpecificCause();
        String state = c instanceof SQLException s ? s.getSQLState() : null;
        if ("23514".equals(state)) return new ApiException(409, checkCode, checkMessage);
        if ("23503".equals(state)) return new ApiException(422, "UNKNOWN_WAREHOUSE", "entrepôt inconnu");
        throw e;
    }
}
