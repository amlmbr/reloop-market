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

import com.reloop.common.config.CorrelationFilter;
import com.reloop.common.event.OutboxWriter;
import com.reloop.common.exception.ApiException;
import com.reloop.stock.config.ReservationProperties;
import com.reloop.stock.dto.AvailabilityResponse;
import com.reloop.stock.dto.MovementResponse;
import com.reloop.stock.dto.MovementPageResponse;
import com.reloop.stock.dto.ReceiptRequest;
import com.reloop.stock.dto.ReservationItemResponse;
import com.reloop.stock.dto.ReservationLineRequest;
import com.reloop.stock.dto.ReservationResponse;
import com.reloop.stock.dto.ReserveRequest;
import com.reloop.stock.dto.StockAdjustmentRequest;
import com.reloop.stock.dto.StockLineResponse;
import com.reloop.stock.dto.StockPageResponse;
import com.reloop.stock.dto.WarehouseResponse;
import com.reloop.stock.entity.ReservationHead;
import com.reloop.stock.mapper.ReservationMapper;
import com.reloop.stock.repository.ReservationRepository;
import com.reloop.stock.repository.StockRepository;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.slf4j.MDC;
import org.springframework.dao.DataIntegrityViolationException;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Transactional;

/**
 * Règles du stock. Toutes les méthodes modifiantes sont appelées dans une transaction (via IdempotencyService.execute ou
 * @Transactional). Disponible = quantity_on_hand - quantity_reserved (jamais stocké). Les mouvements sont des DELTAS.
 *
 * Garanties : (1) une réservation ne peut pas dépasser le disponible (UPDATE sous verrou de ligne + CHECK en base) ;
 * (2) la libération/consommation ne s'applique qu'une fois (UPDATE conditionnel sur le statut : seul le gagnant décrémente) ;
 * (3) chaque changement écrit un mouvement et un événement d'outbox dans la même transaction.
 */
@Service
public class InventoryService {
    private static final Logger log = LoggerFactory.getLogger(InventoryService.class);

    private final StockRepository stockRepo;
    private final ReservationRepository reservationRepo;
    private final OutboxWriter outbox;
    private final ReservationProperties props;

    public InventoryService(StockRepository stockRepo, ReservationRepository reservationRepo, OutboxWriter outbox, ReservationProperties props) {
        this.stockRepo = stockRepo;
        this.reservationRepo = reservationRepo;
        this.outbox = outbox;
        this.props = props;
    }

    // ---- lecture ---------------------------------------------------------------------------------------------
    public List<WarehouseResponse> warehouses() { return stockRepo.warehouses(); }

    public StockPageResponse stock(Integer productId, Long warehouseId, boolean lowOnly, int page, int pageSize) {
        return stockRepo.stockPage(productId, warehouseId, lowOnly, page, pageSize);
    }

    /** Disponible agrégé par référence (Σ physique − réservé). IN_STOCK > 5, LOW de 1 à 5, OUT_OF_STOCK à 0 ; référence inconnue du stock = OUT_OF_STOCK. */
    public List<AvailabilityResponse> availability(List<Integer> productIds) {
        Map<Integer, Long> found = stockRepo.availableByProduct(productIds);
        return productIds.stream().map(id -> {
            long q = found.getOrDefault(id, 0L);
            return new AvailabilityResponse(id, q, q <= 0 ? "OUT_OF_STOCK" : q <= 5 ? "LOW" : "IN_STOCK");
        }).toList();
    }

    public MovementPageResponse movements(Integer productId, Long warehouseId, int page, int pageSize) {
        return stockRepo.movementPage(productId, warehouseId, page, pageSize);
    }

    /** Un paquet du flux de mouvements (gRPC) : voir StockRepository#movementsAfter. */
    public List<MovementResponse> movementsAfter(OffsetDateTime afterAt, long afterId, OffsetDateTime until, String movementType, int limit) {
        return stockRepo.movementsAfter(afterAt, afterId, until, movementType, limit);
    }

    public StockLineResponse stockLine(int productId, long warehouseId) {
        return stockRepo.stockLine(productId, warehouseId).orElseThrow(() -> new ApiException(404, "NOT_FOUND", "ligne de stock introuvable"));
    }

    public List<ReservationResponse> reservations(Long orderId, String status) {
        return reservationRepo.ids(orderId, status).stream().map(this::reservation).toList();
    }

    public ReservationResponse reservation(UUID id) {
        ReservationHead head = reservationRepo.head(id).orElseThrow(() -> new ApiException(404, "NOT_FOUND", "réservation introuvable"));
        return ReservationMapper.toResponse(id, head, reservationRepo.items(id));
    }

    // ---- réception / ajustement ----------------------------------------------------------------------------
    @Transactional
    public StockLineResponse receive(ReceiptRequest in) {
        try {
            stockRepo.upsertReceipt(in.productId(), in.warehouseId(), in.quantity());
        } catch (DataIntegrityViolationException e) {
            throw translate(e, "CAPACITY_EXCEEDED", "capacité de l'entrepôt dépassée");
        }
        movement(in.productId(), in.warehouseId(), "RECEIPT", in.quantity(), 0, null, in.reference());
        return stockLine(in.productId(), in.warehouseId());
    }

    @Transactional
    public StockLineResponse adjust(int productId, StockAdjustmentRequest in) {
        stockLine(productId, in.warehouseId()); // 404 si la ligne n'existe pas
        if (in.reorderThreshold() != null) {
            stockRepo.setReorderThreshold(productId, in.warehouseId(), in.reorderThreshold());
        }
        if (in.quantityDelta() != null && in.quantityDelta() != 0) {
            try {
                stockRepo.addQuantity(productId, in.warehouseId(), in.quantityDelta());
            } catch (DataIntegrityViolationException e) {
                throw translate(e, "INVALID_ADJUSTMENT", "ajustement refusé (stock négatif, inférieur au réservé, ou capacité dépassée)");
            }
            movement(productId, in.warehouseId(), "ADJUSTMENT", in.quantityDelta(), 0, null, in.reason());
        }
        return stockLine(productId, in.warehouseId());
    }

    // ---- réservation -----------------------------------------------------------------------------------------
    @Transactional
    public ReservationResponse reserve(ReserveRequest in, String idemKey) {
        if (new HashSet<>(in.items().stream().map(ReservationLineRequest::productId).toList()).size() != in.items().size()) {
            throw new ApiException(422, "VALIDATION_ERROR", "un produit ne doit apparaître qu'une fois");
        }
        UUID rid = UUID.randomUUID();
        OffsetDateTime expires = OffsetDateTime.now().plus(props.ttl());
        try {
            reservationRepo.insertForOrder(rid, in.orderId(), "order-" + in.orderId() + "-" + idemKey, expires);
        } catch (DataIntegrityViolationException e) {
            throw new ApiException(409, "RESERVATION_EXISTS", "une réservation retenue existe déjà pour cette commande");
        }
        // Ordre de verrouillage stable (produit puis entrepôt) : pas d'interblocage entre réservations concurrentes.
        List<ReservationLineRequest> items = in.items().stream().sorted(Comparator.comparing(ReservationLineRequest::productId)).toList();
        List<Map<String, Object>> payloadItems = new ArrayList<>();
        for (ReservationLineRequest item : items) {
            List<long[]> rows = stockRepo.lockAvailability(item.productId());
            long total = rows.stream().mapToLong(r -> r[1]).sum();
            if (total < item.quantity()) {
                throw new ApiException(409, "INSUFFICIENT_STOCK",
                        "stock insuffisant pour le produit " + item.productId() + " (demandé " + item.quantity() + ", disponible " + total + ")");
            }
            long remaining = item.quantity();
            for (long[] r : rows.stream().sorted((a, b) -> Long.compare(b[1], a[1])).toList()) {
                long take = Math.min(r[1], remaining);
                if (take <= 0) continue;
                int updated = stockRepo.reserveQuantity(take, item.productId(), r[0]);
                if (updated != 1) throw new ApiException(409, "INSUFFICIENT_STOCK", "stock modifié pendant la réservation");
                reservationRepo.insertItem(rid, item.productId(), r[0], take);
                movement(item.productId(), r[0], "RESERVE", 0, (int) take, rid, "order-" + in.orderId());
                payloadItems.add(Map.of("product_id", item.productId(), "warehouse_id", r[0], "quantity", take));
                remaining -= take;
            }
        }
        outbox.write("reservation.created", "reservation", rid.toString(),
                Map.of("reservation_id", rid.toString(), "order_id", in.orderId(), "items", payloadItems));
        return reservation(rid);
    }

    @Transactional
    public ReservationResponse confirm(UUID id) {
        if (reservationRepo.confirm(id) == 1) return reservation(id);
        ReservationResponse r = reservation(id); // 404 si inconnue
        return switch (r.status()) {
            case "CONFIRMED", "CONSUMED" -> r; // rejeu idempotent
            case "ACTIVE" -> throw new ApiException(409, "RESERVATION_EXPIRED", "la réservation a expiré");
            default -> throw new ApiException(409, "RESERVATION_RELEASED", "la réservation a été libérée (" + r.status() + ")");
        };
    }

    @Transactional
    public ReservationResponse release(UUID id, String reason) {
        if (reservationRepo.release(id, reason == null ? "RELEASED" : reason) == 1) {
            releaseStock(id, "RELEASE");
            return reservation(id);
        }
        ReservationResponse r = reservation(id);
        if ("CONSUMED".equals(r.status())) throw new ApiException(409, "RESERVATION_CONSUMED", "déjà expédiée : non libérable");
        return r; // RELEASED / EXPIRED : rejeu sans effet, le stock n'est jamais libéré deux fois
    }

    @Transactional
    public ReservationResponse consume(UUID id) {
        if (reservationRepo.consume(id) == 1) {
            for (ReservationItemResponse it : reservation(id).items()) {
                stockRepo.consume(it.quantity(), it.productId(), it.warehouseId());
                movement(it.productId(), it.warehouseId(), "CONSUME", -it.quantity(), -it.quantity(), id, "shipment");
            }
            return reservation(id);
        }
        ReservationResponse r = reservation(id);
        if ("CONSUMED".equals(r.status())) return r;
        throw new ApiException(409, "RESERVATION_NOT_CONFIRMED", "seule une réservation confirmée peut être expédiée (" + r.status() + ")");
    }

    /** Balayeur : les réservations ACTIVE échues passent à EXPIRED et rendent leur stock (une seule fois). */
    @Transactional
    public int expireDue() {
        List<UUID> ids = reservationRepo.expireDue();
        ids.forEach(i -> releaseStock(i, "RELEASE"));
        if (!ids.isEmpty()) log.info("réservations expirées libérées : {}", ids.size());
        return ids.size();
    }

    // ---- utilitaires -----------------------------------------------------------------------------------------
    private void releaseStock(UUID reservationId, String type) {
        for (ReservationItemResponse it : reservation(reservationId).items()) {
            stockRepo.releaseReserved(it.quantity(), it.productId(), it.warehouseId());
            movement(it.productId(), it.warehouseId(), type, 0, -it.quantity(), reservationId, "release");
        }
    }

    /** Écrit un mouvement ET son événement d'outbox (même transaction que l'appelant). Visible du paquet pour UnitService. */
    void movement(int productId, long warehouseId, String type, int quantityDelta, int reservedDelta, UUID reservationId, String reference) {
        stockRepo.insertMovement(productId, warehouseId, type, quantityDelta, reservedDelta, reservationId, reference, MDC.get(CorrelationFilter.MDC_KEY));
        Map<String, Object> payload = new LinkedHashMap<>();
        payload.put("movement_type", type);
        payload.put("product_id", productId);
        payload.put("warehouse_id", warehouseId);
        payload.put("quantity_delta", quantityDelta);
        payload.put("reserved_delta", reservedDelta);
        // État de l'entrepôt APRÈS le mouvement (même transaction) : le pipeline en tire l'alerte de saturation sans lire la base d'un autre service ni la recalculer à partir d'un historique incomplet.
        StockRepository.Occupancy occupancy = stockRepo.warehouseOccupancy(warehouseId);
        if (occupancy != null) {
            payload.put("warehouse_capacity_units", occupancy.capacityUnits());
            payload.put("warehouse_used_units", occupancy.usedUnits());
        }
        outbox.write("stock.movement", "stock", productId + ":" + warehouseId, payload);
    }

    private ApiException translate(DataIntegrityViolationException e, String checkCode, String checkMessage) {
        Throwable c = e.getMostSpecificCause();
        String state = c instanceof SQLException s ? s.getSQLState() : null;
        if ("23514".equals(state)) return new ApiException(409, checkCode, checkMessage);
        if ("23503".equals(state)) return new ApiException(422, "UNKNOWN_WAREHOUSE", "entrepôt inconnu");
        throw e;
    }
}
