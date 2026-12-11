package com.reloop.stock.repository;

import java.time.OffsetDateTime;
import java.util.ArrayList;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;
import java.util.Optional;
import java.util.UUID;

import com.reloop.stock.dto.MovementPageResponse;
import com.reloop.stock.dto.MovementResponse;
import com.reloop.stock.dto.StockLineResponse;
import com.reloop.stock.dto.StockPageResponse;
import com.reloop.stock.dto.WarehouseResponse;
import org.springframework.jdbc.core.simple.JdbcClient;
import org.springframework.stereotype.Repository;

/**
 * Accès SQL au stock, aux entrepôts et au journal des mouvements (schéma `inventory`, seul propriétaire : stock-service).
 * Les lectures de vues SQL (warehouse_occupancy, stock_availability) sont projetées directement en objets d'API ; les écritures
 * s'exécutent dans la transaction ouverte par la couche services.
 */
@Repository
public class StockRepository {
    private static final String STOCK_COLS = "product_id, warehouse_id, quantity_on_hand, quantity_reserved, quantity_available, reorder_threshold, is_low";

    private final JdbcClient jdbc;

    public StockRepository(JdbcClient jdbc) { this.jdbc = jdbc; }

    // ---- lecture ---------------------------------------------------------------------------------------------
    public List<WarehouseResponse> warehouses() {
        return jdbc.sql("SELECT warehouse_id, code, name, capacity_units, used_units, reserved_units, fill_rate_pct, status "
                        + "FROM warehouse_occupancy ORDER BY warehouse_id")
                .query((rs, n) -> new WarehouseResponse(rs.getLong(1), rs.getString(2), rs.getString(3), rs.getInt(4), rs.getLong(5),
                        rs.getLong(6), rs.getBigDecimal(7).doubleValue(), rs.getString(8))).list();
    }

    private static StockLineResponse stockLineRow(java.sql.ResultSet rs, int n) throws java.sql.SQLException {
        return new StockLineResponse(rs.getInt(1), rs.getLong(2), rs.getInt(3), rs.getInt(4), rs.getInt(5), rs.getInt(6), rs.getBoolean(7));
    }

    public StockPageResponse stockPage(Integer productId, Long warehouseId, boolean lowOnly, int page, int pageSize) {
        StringBuilder where = new StringBuilder(" WHERE 1=1");
        List<Object> p = new ArrayList<>();
        if (productId != null) { where.append(" AND product_id = ?"); p.add(productId); }
        if (warehouseId != null) { where.append(" AND warehouse_id = ?"); p.add(warehouseId); }
        if (lowOnly) where.append(" AND is_low");
        long total = jdbc.sql("SELECT count(*) FROM stock_availability" + where).params(p).query(Long.class).single();
        List<Object> p2 = new ArrayList<>(p);
        p2.add(pageSize);
        p2.add((long) (page - 1) * pageSize);
        List<StockLineResponse> items = jdbc.sql("SELECT " + STOCK_COLS + " FROM stock_availability" + where + " ORDER BY product_id, warehouse_id LIMIT ? OFFSET ?")
                .params(p2).query(StockRepository::stockLineRow).list();
        return new StockPageResponse(items, total, page, pageSize);
    }

    public Optional<StockLineResponse> stockLine(int productId, long warehouseId) {
        return jdbc.sql("SELECT " + STOCK_COLS + " FROM stock_availability WHERE product_id = ? AND warehouse_id = ?")
                .params(productId, warehouseId).query(StockRepository::stockLineRow).optional();
    }

    /** Σ (physique − réservé) par référence, pour les références présentes au stock. */
    public Map<Integer, Long> availableByProduct(List<Integer> productIds) {
        Map<Integer, Long> found = new LinkedHashMap<>();
        jdbc.sql("SELECT product_id, sum(quantity_on_hand - quantity_reserved) FROM stock WHERE product_id = ANY (?) GROUP BY product_id")
                .param(productIds.toArray(new Integer[0])).query((rs, n) -> { found.put(rs.getInt(1), rs.getLong(2)); return 0; }).list();
        return found;
    }

    public MovementPageResponse movementPage(Integer productId, Long warehouseId, int page, int pageSize) {
        StringBuilder where = new StringBuilder(" WHERE 1=1");
        List<Object> p = new ArrayList<>();
        if (productId != null) { where.append(" AND product_id = ?"); p.add(productId); }
        if (warehouseId != null) { where.append(" AND warehouse_id = ?"); p.add(warehouseId); }
        long total = jdbc.sql("SELECT count(*) FROM stock_movements" + where).params(p).query(Long.class).single();
        List<Object> p2 = new ArrayList<>(p);
        p2.add(pageSize);
        p2.add((long) (page - 1) * pageSize);
        List<MovementResponse> items = jdbc.sql("SELECT id, product_id, warehouse_id, movement_type, quantity_delta, reserved_delta, reservation_id, reference, occurred_at "
                        + "FROM stock_movements" + where + " ORDER BY occurred_at DESC, id DESC LIMIT ? OFFSET ?")
                .params(p2).query((rs, n) -> new MovementResponse(rs.getLong(1), rs.getInt(2), rs.getLong(3), rs.getString(4), rs.getInt(5), rs.getInt(6),
                        rs.getObject(7, UUID.class), rs.getString(8), rs.getObject(9, OffsetDateTime.class))).list();
        return new MovementPageResponse(items, total, page, pageSize);
    }

    /**
     * Un paquet du flux de mouvements, du plus ancien au plus récent, après le curseur (date, identifiant) et jusqu'à `until`. Pagination par
     * curseur et non par OFFSET : le coût d'un paquet ne grandit pas avec la position, et une écriture pendant le flux ne décale rien.
     */
    public List<MovementResponse> movementsAfter(OffsetDateTime afterAt, long afterId, OffsetDateTime until, String movementType, int limit) {
        String type = movementType == null || movementType.isBlank() ? "" : " AND movement_type = ?";
        List<Object> p = new ArrayList<>(List.of(afterAt, afterId, until));
        if (!type.isEmpty()) { p.add(movementType); }
        p.add(limit);
        return jdbc.sql("SELECT id, product_id, warehouse_id, movement_type, quantity_delta, reserved_delta, reservation_id, reference, occurred_at "
                        + "FROM stock_movements WHERE (occurred_at, id) > (?, ?) AND occurred_at <= ?" + type + " ORDER BY occurred_at, id LIMIT ?")
                .params(p).query((rs, n) -> new MovementResponse(rs.getLong(1), rs.getInt(2), rs.getLong(3), rs.getString(4), rs.getInt(5), rs.getInt(6),
                        rs.getObject(7, UUID.class), rs.getString(8), rs.getObject(9, OffsetDateTime.class))).list();
    }

    // ---- écriture (dans la transaction de l'appelant) --------------------------------------------------------
    /** Ajoute la quantité reçue (crée la ligne si besoin). Une violation de CHECK/FK (capacité, entrepôt) remonte en DataIntegrityViolationException. */
    public void upsertReceipt(int productId, long warehouseId, int quantity) {
        jdbc.sql("""
                INSERT INTO stock (product_id, warehouse_id, quantity_on_hand) VALUES (?, ?, ?)
                ON CONFLICT (product_id, warehouse_id) DO UPDATE
                  SET quantity_on_hand = stock.quantity_on_hand + EXCLUDED.quantity_on_hand, version = stock.version + 1""")
                .params(productId, warehouseId, quantity).update();
    }

    public void setReorderThreshold(int productId, long warehouseId, int threshold) {
        jdbc.sql("UPDATE stock SET reorder_threshold = ?, version = version + 1 WHERE product_id = ? AND warehouse_id = ?")
                .params(threshold, productId, warehouseId).update();
    }

    public void addQuantity(int productId, long warehouseId, int delta) {
        jdbc.sql("UPDATE stock SET quantity_on_hand = quantity_on_hand + ?, version = version + 1 WHERE product_id = ? AND warehouse_id = ?")
                .params(delta, productId, warehouseId).update();
    }

    /** Verrouille les lignes de stock d'une référence (ordre stable par entrepôt) et renvoie {warehouse_id, disponible}. */
    public List<long[]> lockAvailability(int productId) {
        return jdbc.sql("""
                SELECT warehouse_id, quantity_on_hand - quantity_reserved AS avail FROM stock
                WHERE product_id = ? ORDER BY warehouse_id FOR UPDATE""")
                .param(productId).query((rs, n) -> new long[]{rs.getLong(1), rs.getLong(2)}).list();
    }

    /** Réserve `quantity` unités si le disponible le permet ; renvoie le nombre de lignes modifiées (1 = réussi). */
    public int reserveQuantity(long quantity, int productId, long warehouseId) {
        return jdbc.sql("""
                UPDATE stock SET quantity_reserved = quantity_reserved + ?, version = version + 1
                WHERE product_id = ? AND warehouse_id = ? AND quantity_on_hand - quantity_reserved >= ?""")
                .params(quantity, productId, warehouseId, quantity).update();
    }

    public void releaseReserved(int quantity, int productId, long warehouseId) {
        jdbc.sql("UPDATE stock SET quantity_reserved = quantity_reserved - ?, version = version + 1 WHERE product_id = ? AND warehouse_id = ?")
                .params(quantity, productId, warehouseId).update();
    }

    public void consume(int quantity, int productId, long warehouseId) {
        jdbc.sql("UPDATE stock SET quantity_on_hand = quantity_on_hand - ?, quantity_reserved = quantity_reserved - ?, version = version + 1 "
                        + "WHERE product_id = ? AND warehouse_id = ?")
                .params(quantity, quantity, productId, warehouseId).update();
    }

    /** Capacité de l'entrepôt et unités physiquement présentes (somme du stock en main) : la MÊME mesure que la vue `warehouse_occupancy`, lue dans la transaction du mouvement. */
    public Occupancy warehouseOccupancy(long warehouseId) {
        return jdbc.sql("SELECT w.capacity_units, COALESCE(SUM(s.quantity_on_hand), 0)::bigint FROM warehouses w LEFT JOIN stock s ON s.warehouse_id = w.id WHERE w.id = ? GROUP BY w.capacity_units")
                .params(warehouseId).query((rs, n) -> new Occupancy(rs.getInt(1), rs.getLong(2))).optional().orElse(null);
    }

    public record Occupancy(int capacityUnits, long usedUnits) {
    }

    public void insertMovement(int productId, long warehouseId, String type, int quantityDelta, int reservedDelta, UUID reservationId,
                               String reference, String correlationId) {
        jdbc.sql("""
                INSERT INTO stock_movements (product_id, warehouse_id, movement_type, quantity_delta, reserved_delta, reservation_id, reference, correlation_id)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)""")
                .params(productId, warehouseId, type, quantityDelta, reservedDelta, reservationId, reference, correlationId).update();
    }
}
