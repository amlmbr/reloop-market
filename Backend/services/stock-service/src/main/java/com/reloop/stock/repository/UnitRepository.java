package com.reloop.stock.repository;

import java.time.OffsetDateTime;
import java.util.ArrayList;
import java.util.List;
import java.util.Map;
import java.util.Optional;
import java.util.UUID;

import com.reloop.stock.dto.QualityCheckResponse;
import com.reloop.stock.dto.UnitEventResponse;
import com.reloop.stock.dto.UnitPageResponse;
import com.reloop.stock.dto.UnitResponse;
import org.springframework.jdbc.core.simple.JdbcClient;
import org.springframework.stereotype.Repository;
import tools.jackson.databind.json.JsonMapper;

/** Accès SQL aux exemplaires traçables (units, quality_checks, unit_events). L'historique unit_events est append-only. */
@Repository
public class UnitRepository {
    private static final String UNIT_COLS = "id, product_id, warehouse_id, serial_number, status, grade, origin, reservation_id, installed_on, "
            + "received_at, certified_at, installed_at";

    private final JdbcClient jdbc;
    private final JsonMapper mapper;

    public UnitRepository(JdbcClient jdbc, JsonMapper mapper) {
        this.jdbc = jdbc;
        this.mapper = mapper;
    }

    private static UnitResponse unitRow(java.sql.ResultSet rs, int n) throws java.sql.SQLException {
        return new UnitResponse(rs.getObject(1, UUID.class), rs.getInt(2), rs.getLong(3), rs.getString(4), rs.getString(5), rs.getString(6), rs.getString(7),
                rs.getObject(8, UUID.class), rs.getString(9), rs.getObject(10, OffsetDateTime.class), rs.getObject(11, OffsetDateTime.class),
                rs.getObject(12, OffsetDateTime.class));
    }

    @SuppressWarnings("unchecked")
    private Map<String, Object> json(String s) {
        if (s == null || s.isBlank()) return Map.of();
        return mapper.readValue(s, Map.class);
    }

    // ---- lecture ---------------------------------------------------------------------------------------------
    public Optional<UnitResponse> find(UUID id) {
        return jdbc.sql("SELECT " + UNIT_COLS + " FROM units WHERE id = ?").param(id).query(UnitRepository::unitRow).optional();
    }

    /** Lecture sous verrou de ligne : deux transitions concurrentes du même exemplaire sont sérialisées. */
    public Optional<UnitResponse> findForUpdate(UUID id) {
        return jdbc.sql("SELECT " + UNIT_COLS + " FROM units WHERE id = ? FOR UPDATE").param(id).query(UnitRepository::unitRow).optional();
    }

    public UnitPageResponse page(Integer productId, Long warehouseId, String status, int page, int pageSize) {
        StringBuilder where = new StringBuilder(" WHERE 1=1");
        List<Object> p = new ArrayList<>();
        if (productId != null) { where.append(" AND product_id = ?"); p.add(productId); }
        if (warehouseId != null) { where.append(" AND warehouse_id = ?"); p.add(warehouseId); }
        if (status != null) { where.append(" AND status = ?"); p.add(status); }
        long total = jdbc.sql("SELECT count(*) FROM units" + where).params(p).query(Long.class).single();
        List<Object> p2 = new ArrayList<>(p);
        p2.add(pageSize);
        p2.add((long) (page - 1) * pageSize);
        List<UnitResponse> items = jdbc.sql("SELECT " + UNIT_COLS + " FROM units" + where + " ORDER BY received_at DESC, serial_number LIMIT ? OFFSET ?")
                .params(p2).query(UnitRepository::unitRow).list();
        return new UnitPageResponse(items, total, page, pageSize);
    }

    /** Exemplaires disponibles (IN_STOCK) de plusieurs produits en UNE requête ; au plus {@code perProduct} par produit, même ordre que {@link #page}. */
    public List<UnitResponse> inStockByProduct(List<Integer> productIds, int perProduct) {
        return jdbc.sql("SELECT " + UNIT_COLS + " FROM (SELECT " + UNIT_COLS + ", row_number() OVER (PARTITION BY product_id "
                        + "ORDER BY received_at DESC, serial_number) AS rn FROM units WHERE status = 'IN_STOCK' AND product_id = ANY (?)) ranked "
                        + "WHERE rn <= ? ORDER BY product_id, rn")
                .params(productIds.toArray(new Integer[0]), perProduct).query(UnitRepository::unitRow).list();
    }

    public List<QualityCheckResponse> qualityChecks(UUID unitId) {
        return jdbc.sql("SELECT id, check_type, result, grade, measurements::text, notes, inspector, checked_at FROM quality_checks "
                        + "WHERE unit_id = ? ORDER BY checked_at, id").param(unitId)
                .query((rs, n) -> new QualityCheckResponse(rs.getLong(1), rs.getString(2), rs.getString(3), rs.getString(4), json(rs.getString(5)), rs.getString(6),
                        rs.getString(7), rs.getObject(8, OffsetDateTime.class))).list();
    }

    public List<UnitEventResponse> events(UUID unitId) {
        return jdbc.sql("SELECT id, event_type, from_status, to_status, actor, detail::text, occurred_at FROM unit_events "
                        + "WHERE unit_id = ? ORDER BY occurred_at, id").param(unitId)
                .query((rs, n) -> new UnitEventResponse(rs.getLong(1), rs.getString(2), rs.getString(3), rs.getString(4), rs.getString(5), json(rs.getString(6)),
                        rs.getObject(7, OffsetDateTime.class))).list();
    }

    // ---- écriture (dans la transaction de l'appelant) --------------------------------------------------------
    /** Une violation d'unicité (numéro de série) ou de clé étrangère (entrepôt) remonte en DataIntegrityViolationException. */
    public void insert(UUID id, int productId, long warehouseId, String serialNumber, String origin) {
        jdbc.sql("INSERT INTO units (id, product_id, warehouse_id, serial_number, origin) VALUES (?, ?, ?, ?, ?)")
                .params(id, productId, warehouseId, serialNumber, origin).update();
    }

    public void insertEvent(UUID unitId, String type, String from, String to, String actor, Map<String, Object> detail) {
        jdbc.sql("INSERT INTO unit_events (unit_id, event_type, from_status, to_status, actor, detail) VALUES (?, ?, ?, ?, ?, ?::jsonb)")
                .params(unitId, type, from, to, actor, mapper.writeValueAsString(detail)).update();
    }

    public void insertQualityCheck(UUID unitId, String type, String result, String grade, Map<String, Object> measurements, String notes, String inspector) {
        jdbc.sql("INSERT INTO quality_checks (unit_id, check_type, result, grade, measurements, notes, inspector) VALUES (?, ?, ?, ?, ?::jsonb, ?, ?)")
                .params(unitId, type, result, grade, mapper.writeValueAsString(measurements == null ? Map.of() : measurements), notes, inspector).update();
    }

    public void certify(UUID id, String grade) {
        jdbc.sql("UPDATE units SET status = 'IN_STOCK', grade = ?, certified_at = now(), version = version + 1 WHERE id = ?").params(grade, id).update();
    }

    public void regrade(UUID id, String grade) {
        jdbc.sql("UPDATE units SET grade = ?, version = version + 1 WHERE id = ?").params(grade, id).update();
    }

    public void reject(UUID id) {
        jdbc.sql("UPDATE units SET status = 'REJECTED', version = version + 1 WHERE id = ?").params(id).update();
    }

    public void markReserved(UUID id, UUID reservationId) {
        jdbc.sql("UPDATE units SET status = 'RESERVED', reservation_id = ?, version = version + 1 WHERE id = ?").params(reservationId, id).update();
    }

    public void markInstalled(UUID id, String installedOn) {
        jdbc.sql("UPDATE units SET status = 'INSTALLED', installed_on = ?, installed_at = now(), version = version + 1 WHERE id = ?").params(installedOn, id).update();
    }
}
