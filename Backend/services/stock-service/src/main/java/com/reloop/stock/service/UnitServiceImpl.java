package com.reloop.stock.service;

import java.sql.SQLException;
import java.time.OffsetDateTime;
import java.util.ArrayList;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;
import java.util.Set;
import java.util.UUID;

import com.reloop.common.event.OutboxWriter;
import com.reloop.common.exception.ApiException;
import com.reloop.stock.dto.CreateUnitRequest;
import com.reloop.stock.dto.QualityCheckRequest;
import com.reloop.stock.dto.ReceiptRequest;
import com.reloop.stock.dto.StockAdjustmentRequest;
import com.reloop.stock.dto.UnitDetailResponse;
import com.reloop.stock.dto.UnitInstallRequest;
import com.reloop.stock.dto.UnitPageResponse;
import com.reloop.stock.dto.UnitReserveRequest;
import com.reloop.stock.dto.UnitResponse;
import com.reloop.stock.entity.QualityCheck;
import com.reloop.stock.entity.Reservation;
import com.reloop.stock.entity.Unit;
import com.reloop.stock.entity.UnitEvent;
import com.reloop.stock.mapper.UnitMapper;
import com.reloop.stock.repository.QualityCheckRepository;
import com.reloop.stock.repository.ReservationRepository;
import com.reloop.stock.repository.StockLevelRepository;
import com.reloop.stock.repository.UnitEventRepository;
import com.reloop.stock.repository.UnitRepository;
import lombok.RequiredArgsConstructor;
import org.springframework.dao.DataIntegrityViolationException;
import org.springframework.data.domain.Page;
import org.springframework.data.domain.PageRequest;
import org.springframework.data.domain.Sort;
import org.springframework.data.jpa.domain.Specification;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Transactional;

/**
 * Traçabilité des exemplaires (extension A2). Toute transition charge l'exemplaire SOUS VERROU (SELECT … FOR NO KEY UPDATE) : deux réservations concurrentes du même
 * exemplaire ne peuvent pas réussir toutes les deux. L'état renvoyé à l'appelant est RELU en base (projection) : un déclencheur SQL peut avoir modifié l'exemplaire
 * (libération à l'expiration de sa réservation), l'entité déjà chargée n'est donc jamais la source de la réponse.
 */
@Service
@RequiredArgsConstructor
public class UnitServiceImpl implements UnitService {
    private static final Set<String> CHECK_TYPES = Set.of("VISUAL", "FUNCTIONAL", "ELECTRICAL", "PRESSURE", "CLEANING");
    private static final Set<String> GRADES = Set.of("A", "B", "C");
    private static final int DEFAULT_TTL_MINUTES = 1440;
    private static final int MAX_UNITS_PER_PRODUCT = 100;   // même borne que page_size du REST

    private final UnitRepository units;
    private final QualityCheckRepository qualityChecks;
    private final UnitEventRepository unitEvents;
    private final ReservationRepository reservations;
    private final StockLevelRepository stock;
    private final StockMovementRecorder recorder;
    private final OutboxWriter outbox;
    private final InventoryService inventory;
    private final UnitMapper mapper;

    // ---- lecture ---------------------------------------------------------------------------------------------
    @Override
    @Transactional(readOnly = true)
    public UnitResponse unit(UUID id) {
        return units.findResponse(id).orElseThrow(() -> new ApiException(404, "NOT_FOUND", "exemplaire introuvable"));
    }

    private Unit lock(UUID id) {
        return units.lockById(id).orElseThrow(() -> new ApiException(404, "NOT_FOUND", "exemplaire introuvable"));
    }

    @Override
    @Transactional(readOnly = true)
    public UnitPageResponse units(Integer productId, Long warehouseId, String status, int page, int pageSize) {
        Specification<Unit> spec = Specification.<Unit>unrestricted()
                .and((r, q, cb) -> productId == null ? null : cb.equal(r.get("productId"), productId))
                .and((r, q, cb) -> warehouseId == null ? null : cb.equal(r.get("warehouseId"), warehouseId))
                .and((r, q, cb) -> status == null ? null : cb.equal(r.get("status"), status));
        Page<Unit> result = units.findAll(spec, PageRequest.of(page - 1, pageSize, Sort.by(Sort.Order.desc("receivedAt"), Sort.Order.asc("serialNumber"))));
        return new UnitPageResponse(result.map(mapper::toResponse).getContent(), result.getTotalElements(), page, pageSize);
    }

    @Override
    @Transactional(readOnly = true)
    public Map<Integer, List<UnitResponse>> inStockByProduct(List<Integer> productIds) {
        Map<Integer, List<UnitResponse>> out = new LinkedHashMap<>();
        productIds.forEach(id -> out.put(id, new ArrayList<>()));
        units.inStockByProduct(productIds, MAX_UNITS_PER_PRODUCT).forEach(u -> out.get(u.getProductId()).add(mapper.toResponse(u)));
        return out;
    }

    @Override
    @Transactional(readOnly = true)
    public UnitDetailResponse detail(UUID id) {
        UnitResponse u = unit(id);
        return mapper.toDetail(u, qualityChecks.findByUnitIdOrderByCheckedAtAscIdAsc(id), unitEvents.findByUnitIdOrderByOccurredAtAscIdAsc(id));
    }

    // ---- écriture --------------------------------------------------------------------------------------------
    private void history(Unit unit, String type, String from, String to, String actor, Map<String, Object> detail) {
        unitEvents.save(new UnitEvent(unit, type, from, to, actor, mapper.write(detail)));
    }

    private void event(String type, Unit u, Map<String, Object> extra) {
        Map<String, Object> payload = new LinkedHashMap<>();
        payload.put("unit_id", u.getId().toString());
        payload.put("product_id", u.getProductId());
        payload.put("warehouse_id", u.getWarehouseId());
        payload.putAll(extra);
        outbox.write(type, "unit", u.getId().toString(), payload);
    }

    @Override
    @Transactional
    public UnitResponse receive(CreateUnitRequest in, String actor) {
        Unit unit = Unit.received(in.productId(), in.warehouseId(), in.serialNumber().trim(), in.origin());
        try {
            units.saveAndFlush(unit);
        } catch (DataIntegrityViolationException e) {
            Throwable c = e.getMostSpecificCause();
            String state = c instanceof SQLException s ? s.getSQLState() : null;
            if ("23505".equals(state)) throw new ApiException(409, "SERIAL_EXISTS", "ce numéro de série existe déjà");
            if ("23503".equals(state)) throw new ApiException(422, "UNKNOWN_WAREHOUSE", "entrepôt inconnu");
            throw e;
        }
        history(unit, "RECEIVED", null, "PENDING_QC", actor, Map.of("serial_number", in.serialNumber().trim()));
        event("unit.received", unit, Map.of("serial_number", unit.getSerialNumber()));
        return unit(unit.getId());
    }

    @Override
    @Transactional
    public UnitDetailResponse qualityCheck(UUID id, QualityCheckRequest in, String actor) {
        String type = in.checkType().toUpperCase();
        String result = in.result().toUpperCase();
        if (!CHECK_TYPES.contains(type)) throw new ApiException(422, "VALIDATION_ERROR", "check_type : " + String.join(", ", CHECK_TYPES.stream().sorted().toList()));
        if (!result.equals("PASS") && !result.equals("FAIL")) throw new ApiException(422, "VALIDATION_ERROR", "result : PASS ou FAIL");
        String grade = in.grade() == null ? null : in.grade().toUpperCase();
        if (grade != null && !GRADES.contains(grade)) throw new ApiException(422, "VALIDATION_ERROR", "grade : A, B ou C");
        if (result.equals("PASS") && grade == null) throw new ApiException(422, "VALIDATION_ERROR", "un contrôle réussi exige un grade (A, B ou C)");

        Unit u = lock(id);
        String before = u.getStatus();
        if (!before.equals("PENDING_QC") && !before.equals("IN_STOCK")) {
            throw new ApiException(409, "UNIT_NOT_CHECKABLE", "contrôle impossible : l'exemplaire est « " + before + " »");
        }
        qualityChecks.save(new QualityCheck(u, type, result, grade, mapper.write(in.measurements()), in.notes(), actor));

        String after = before;
        if (result.equals("PASS")) {
            if (before.equals("PENDING_QC")) {
                inventory.receive(new ReceiptRequest(u.getProductId(), u.getWarehouseId(), 1, "unit:" + u.getSerialNumber())); // +1 au stock (409 si capacité dépassée)
                u.certify(grade, OffsetDateTime.now());
                after = "IN_STOCK";
            } else {
                u.regrade(grade);
            }
        } else {
            if (before.equals("IN_STOCK")) {
                inventory.adjust(u.getProductId(), new StockAdjustmentRequest(u.getWarehouseId(), null, -1, "unit-rejected:" + u.getSerialNumber())); // −1 au stock
            }
            u.reject();
            after = "REJECTED";
        }
        Map<String, Object> detail = new LinkedHashMap<>();
        detail.put("check_type", type);
        detail.put("result", result);
        detail.put("grade", grade);
        history(u, "QUALITY_CHECK", before, after, actor, detail);
        event("unit.quality_checked", u, Map.of("check_type", type, "result", result, "grade", grade == null ? "" : grade, "status", after));
        units.flush();
        return detail(id);
    }

    @Override
    @Transactional
    public UnitResponse reserve(UUID id, UnitReserveRequest in, String idemKey, String actor) {
        Unit u = lock(id);
        if (u.getStatus().equals("RESERVED")) {
            UUID owner = reservations.findRepairId(u.getReservationId()).orElse(null);
            if (in.repairId().equals(owner)) return unit(id); // rejeu : déjà réservé pour CETTE réparation
            throw new ApiException(409, "UNIT_NOT_AVAILABLE", "l'exemplaire est déjà réservé pour une autre réparation");
        }
        if (!u.getStatus().equals("IN_STOCK")) {
            throw new ApiException(409, "UNIT_NOT_AVAILABLE", "l'exemplaire n'est pas réservable : état « " + u.getStatus() + " » (seul un exemplaire certifié en stock l'est)");
        }
        int ttl = in.ttlMinutes() == null ? DEFAULT_TTL_MINUTES : in.ttlMinutes();
        OffsetDateTime expires = OffsetDateTime.now().plusMinutes(ttl);
        Reservation reservation = Reservation.forRepair(in.repairId(), "repair-" + in.repairId() + "-" + idemKey, expires);
        try {
            reservations.saveAndFlush(reservation);
        } catch (DataIntegrityViolationException e) {
            throw new ApiException(409, "REPAIR_ALREADY_HAS_UNIT", "cette réparation a déjà un exemplaire réservé");
        }
        int updated = stock.reserveQuantity(1, u.getProductId(), u.getWarehouseId());
        if (updated != 1) throw new ApiException(409, "INSUFFICIENT_STOCK", "le stock de cette référence n'est plus disponible");
        reservation.addItem(u.getProductId(), u.getWarehouseId(), 1);
        recorder.record(u.getProductId(), u.getWarehouseId(), "RESERVE", 0, 1, reservation.getId(), "repair-" + in.repairId());
        u.reserve(reservation.getId());
        history(u, "RESERVED", "IN_STOCK", "RESERVED", actor,
                Map.of("repair_id", in.repairId().toString(), "reservation_id", reservation.getId().toString(), "expires_at", expires.toString()));
        event("unit.reserved", u, Map.of("repair_id", in.repairId().toString(), "reservation_id", reservation.getId().toString(), "expires_at", expires.toString()));
        units.flush();
        return unit(id);
    }

    /** Libère l'exemplaire (annulation de la réparation). Le déclencheur SQL le remet en stock, écrit l'historique et l'événement `unit.released`. */
    @Override
    @Transactional
    public UnitResponse release(UUID id, String reason) {
        Unit u = lock(id);
        if (!u.getStatus().equals("RESERVED")) return unit(id); // rejeu : déjà libéré (ou jamais réservé) -> aucun effet
        inventory.release(u.getReservationId(), reason == null || reason.isBlank() ? "REPAIR_CANCELLED" : reason);
        return unit(id);
    }

    @Override
    @Transactional
    public UnitResponse install(UUID id, UnitInstallRequest in, String actor) {
        Unit u = lock(id);
        if (u.getStatus().equals("INSTALLED") && in.installedOn().equals(u.getInstalledOn())) return unit(id); // rejeu
        UUID owner = u.getReservationId() == null ? null : reservations.findRepairId(u.getReservationId()).orElse(null);
        if (!u.getStatus().equals("RESERVED") || !in.repairId().equals(owner)) {
            throw new ApiException(409, "UNIT_NOT_RESERVED_FOR_REPAIR", "l'exemplaire n'est pas réservé pour cette réparation (état « " + u.getStatus() + " »)");
        }
        UUID reservationId = u.getReservationId();
        inventory.confirm(reservationId);   // 409 RESERVATION_EXPIRED si la réservation a expiré
        inventory.consume(reservationId);   // sort la pièce du stock (CONSUME : −1 physique, −1 réservé)
        u.install(in.installedOn(), OffsetDateTime.now());
        history(u, "INSTALLED", "RESERVED", "INSTALLED", actor, Map.of("repair_id", in.repairId().toString(), "installed_on", in.installedOn()));
        event("unit.installed", u, Map.of("repair_id", in.repairId().toString(), "installed_on", in.installedOn()));
        units.flush();
        return unit(id);
    }
}
