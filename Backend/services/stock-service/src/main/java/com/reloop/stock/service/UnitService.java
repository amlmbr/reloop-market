package com.reloop.stock.service;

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
import com.reloop.stock.mapper.UnitMapper;
import com.reloop.stock.repository.ReservationRepository;
import com.reloop.stock.repository.StockRepository;
import com.reloop.stock.repository.UnitRepository;
import org.springframework.dao.DataIntegrityViolationException;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Transactional;

/**
 * Traçabilité des exemplaires (extension A2). Chaque changement d'état écrit, dans la MÊME transaction : l'historique de l'exemplaire
 * (append-only), l'événement d'outbox, et — quand le stock est concerné — le mouvement de stock. Le stock n'augmente qu'à la
 * certification ; la réservation d'un exemplaire est une réservation ordinaire (repair_id), donc soumise aux mêmes invariants.
 * Toute transition est un UPDATE sous verrou de ligne (SELECT … FOR UPDATE) : deux réservations concurrentes du même exemplaire
 * ne peuvent pas réussir toutes les deux.
 */
@Service
public class UnitService {
    private static final Set<String> CHECK_TYPES = Set.of("VISUAL", "FUNCTIONAL", "ELECTRICAL", "PRESSURE", "CLEANING");
    private static final Set<String> GRADES = Set.of("A", "B", "C");
    private static final int DEFAULT_TTL_MINUTES = 1440;
    private static final int MAX_UNITS_PER_PRODUCT = 100;   // même borne que page_size du REST

    private final UnitRepository unitRepo;
    private final ReservationRepository reservationRepo;
    private final StockRepository stockRepo;
    private final OutboxWriter outbox;
    private final InventoryService inventory;

    public UnitService(UnitRepository unitRepo, ReservationRepository reservationRepo, StockRepository stockRepo, OutboxWriter outbox,
                       InventoryService inventory) {
        this.unitRepo = unitRepo;
        this.reservationRepo = reservationRepo;
        this.stockRepo = stockRepo;
        this.outbox = outbox;
        this.inventory = inventory;
    }

    // ---- lecture ---------------------------------------------------------------------------------------------
    public UnitResponse unit(UUID id) {
        return unitRepo.find(id).orElseThrow(() -> new ApiException(404, "NOT_FOUND", "exemplaire introuvable"));
    }

    private UnitResponse lock(UUID id) {
        return unitRepo.findForUpdate(id).orElseThrow(() -> new ApiException(404, "NOT_FOUND", "exemplaire introuvable"));
    }

    public UnitPageResponse units(Integer productId, Long warehouseId, String status, int page, int pageSize) {
        return unitRepo.page(productId, warehouseId, status, page, pageSize);
    }

    /** Exemplaires certifiés disponibles par produit (lecture groupée du contrat gRPC) : une entrée par produit demandé, vide s'il n'en a aucun. */
    public Map<Integer, List<UnitResponse>> inStockByProduct(List<Integer> productIds) {
        Map<Integer, List<UnitResponse>> out = new LinkedHashMap<>();
        productIds.forEach(id -> out.put(id, new ArrayList<>()));
        unitRepo.inStockByProduct(productIds, MAX_UNITS_PER_PRODUCT).forEach(u -> out.get(u.productId()).add(u));
        return out;
    }

    public UnitDetailResponse detail(UUID id) {
        UnitResponse u = unit(id);
        return UnitMapper.toDetail(u, unitRepo.qualityChecks(id), unitRepo.events(id));
    }

    // ---- écriture --------------------------------------------------------------------------------------------
    private void history(UUID unitId, String type, String from, String to, String actor, Map<String, Object> detail) {
        unitRepo.insertEvent(unitId, type, from, to, actor, detail);
    }

    private void event(String type, UnitResponse u, Map<String, Object> extra) {
        Map<String, Object> payload = new LinkedHashMap<>();
        payload.put("unit_id", u.id().toString());
        payload.put("product_id", u.productId());
        payload.put("warehouse_id", u.warehouseId());
        payload.putAll(extra);
        outbox.write(type, "unit", u.id().toString(), payload);
    }

    @Transactional
    public UnitResponse receive(CreateUnitRequest in, String actor) {
        UUID id = UUID.randomUUID();
        try {
            unitRepo.insert(id, in.productId(), in.warehouseId(), in.serialNumber().trim(), in.origin());
        } catch (DataIntegrityViolationException e) {
            Throwable c = e.getMostSpecificCause();
            String state = c instanceof java.sql.SQLException s ? s.getSQLState() : null;
            if ("23505".equals(state)) throw new ApiException(409, "SERIAL_EXISTS", "ce numéro de série existe déjà");
            if ("23503".equals(state)) throw new ApiException(422, "UNKNOWN_WAREHOUSE", "entrepôt inconnu");
            throw e;
        }
        history(id, "RECEIVED", null, "PENDING_QC", actor, Map.of("serial_number", in.serialNumber().trim()));
        UnitResponse u = unit(id);
        event("unit.received", u, Map.of("serial_number", u.serialNumber()));
        return u;
    }

    @Transactional
    public UnitDetailResponse qualityCheck(UUID id, QualityCheckRequest in, String actor) {
        String type = in.checkType().toUpperCase();
        String result = in.result().toUpperCase();
        if (!CHECK_TYPES.contains(type)) throw new ApiException(422, "VALIDATION_ERROR", "check_type : " + String.join(", ", CHECK_TYPES.stream().sorted().toList()));
        if (!result.equals("PASS") && !result.equals("FAIL")) throw new ApiException(422, "VALIDATION_ERROR", "result : PASS ou FAIL");
        String grade = in.grade() == null ? null : in.grade().toUpperCase();
        if (grade != null && !GRADES.contains(grade)) throw new ApiException(422, "VALIDATION_ERROR", "grade : A, B ou C");
        if (result.equals("PASS") && grade == null) throw new ApiException(422, "VALIDATION_ERROR", "un contrôle réussi exige un grade (A, B ou C)");

        UnitResponse u = lock(id);
        if (!u.status().equals("PENDING_QC") && !u.status().equals("IN_STOCK")) {
            throw new ApiException(409, "UNIT_NOT_CHECKABLE", "contrôle impossible : l'exemplaire est « " + u.status() + " »");
        }
        unitRepo.insertQualityCheck(id, type, result, grade, in.measurements(), in.notes(), actor);

        String after = u.status();
        if (result.equals("PASS")) {
            if (u.status().equals("PENDING_QC")) {
                inventory.receive(new ReceiptRequest(u.productId(), u.warehouseId(), 1, "unit:" + u.serialNumber())); // +1 au stock (409 si capacité dépassée)
                unitRepo.certify(id, grade);
                after = "IN_STOCK";
            } else {
                unitRepo.regrade(id, grade);
            }
        } else {
            if (u.status().equals("IN_STOCK")) {
                inventory.adjust(u.productId(), new StockAdjustmentRequest(u.warehouseId(), null, -1, "unit-rejected:" + u.serialNumber())); // −1 au stock
            }
            unitRepo.reject(id);
            after = "REJECTED";
        }
        Map<String, Object> detail = new LinkedHashMap<>();
        detail.put("check_type", type);
        detail.put("result", result);
        detail.put("grade", grade);
        history(id, "QUALITY_CHECK", u.status(), after, actor, detail);
        event("unit.quality_checked", u, Map.of("check_type", type, "result", result, "grade", grade == null ? "" : grade, "status", after));
        return detail(id);
    }

    @Transactional
    public UnitResponse reserve(UUID id, UnitReserveRequest in, String idemKey, String actor) {
        UnitResponse u = lock(id);
        if (u.status().equals("RESERVED")) {
            UUID owner = reservationRepo.repairIdOf(u.reservationId()).orElse(null);
            if (in.repairId().equals(owner)) return u; // rejeu : déjà réservé pour CETTE réparation
            throw new ApiException(409, "UNIT_NOT_AVAILABLE", "l'exemplaire est déjà réservé pour une autre réparation");
        }
        if (!u.status().equals("IN_STOCK")) {
            throw new ApiException(409, "UNIT_NOT_AVAILABLE", "l'exemplaire n'est pas réservable : état « " + u.status() + " » (seul un exemplaire certifié en stock l'est)");
        }
        int ttl = in.ttlMinutes() == null ? DEFAULT_TTL_MINUTES : in.ttlMinutes();
        UUID rid = UUID.randomUUID();
        OffsetDateTime expires = OffsetDateTime.now().plusMinutes(ttl);
        try {
            reservationRepo.insertForRepair(rid, in.repairId(), "repair-" + in.repairId() + "-" + idemKey, expires);
        } catch (DataIntegrityViolationException e) {
            throw new ApiException(409, "REPAIR_ALREADY_HAS_UNIT", "cette réparation a déjà un exemplaire réservé");
        }
        int updated = stockRepo.reserveQuantity(1, u.productId(), u.warehouseId());
        if (updated != 1) throw new ApiException(409, "INSUFFICIENT_STOCK", "le stock de cette référence n'est plus disponible");
        reservationRepo.insertItem(rid, u.productId(), u.warehouseId(), 1);
        inventory.movement(u.productId(), u.warehouseId(), "RESERVE", 0, 1, rid, "repair-" + in.repairId());
        unitRepo.markReserved(id, rid);
        history(id, "RESERVED", "IN_STOCK", "RESERVED", actor, Map.of("repair_id", in.repairId().toString(), "reservation_id", rid.toString(), "expires_at", expires.toString()));
        event("unit.reserved", u, Map.of("repair_id", in.repairId().toString(), "reservation_id", rid.toString(), "expires_at", expires.toString()));
        return unit(id);
    }

    /** Libère l'exemplaire (annulation de la réparation). Le déclencheur SQL le remet en stock, écrit l'historique et l'événement `unit.released`. */
    @Transactional
    public UnitResponse release(UUID id, String reason) {
        UnitResponse u = lock(id);
        if (!u.status().equals("RESERVED")) return u; // rejeu : déjà libéré (ou jamais réservé) -> aucun effet
        inventory.release(u.reservationId(), reason == null || reason.isBlank() ? "REPAIR_CANCELLED" : reason);
        return unit(id);
    }

    @Transactional
    public UnitResponse install(UUID id, UnitInstallRequest in, String actor) {
        UnitResponse u = lock(id);
        if (u.status().equals("INSTALLED") && in.installedOn().equals(u.installedOn())) return u; // rejeu
        UUID owner = u.reservationId() == null ? null : reservationRepo.repairIdOf(u.reservationId()).orElse(null);
        if (!u.status().equals("RESERVED") || !in.repairId().equals(owner)) {
            throw new ApiException(409, "UNIT_NOT_RESERVED_FOR_REPAIR", "l'exemplaire n'est pas réservé pour cette réparation (état « " + u.status() + " »)");
        }
        inventory.confirm(u.reservationId());   // 409 RESERVATION_EXPIRED si la réservation a expiré
        inventory.consume(u.reservationId());   // sort la pièce du stock (CONSUME : −1 physique, −1 réservé)
        unitRepo.markInstalled(id, in.installedOn());
        history(id, "INSTALLED", "RESERVED", "INSTALLED", actor, Map.of("repair_id", in.repairId().toString(), "installed_on", in.installedOn()));
        event("unit.installed", u, Map.of("repair_id", in.repairId().toString(), "installed_on", in.installedOn()));
        return unit(id);
    }
}
