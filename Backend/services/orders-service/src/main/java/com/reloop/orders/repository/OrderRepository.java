package com.reloop.orders.repository;

import java.time.OffsetDateTime;
import java.util.ArrayList;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;
import java.util.Optional;
import java.util.UUID;

import com.reloop.orders.dto.OrderHistoryResponse;
import com.reloop.orders.dto.OrderLineResponse;
import com.reloop.orders.dto.OrderPageResponse;
import com.reloop.orders.dto.OrderResponse;
import com.reloop.orders.dto.SagaResponse;
import org.springframework.jdbc.core.simple.JdbcClient;
import org.springframework.stereotype.Repository;
import tools.jackson.databind.json.JsonMapper;

/** Accès SQL au schéma `orders` : commandes, lignes, historique de statuts, saga. Les transactions sont ouvertes par la couche services. */
@Repository
public class OrderRepository {
    private static final String ORDER_COLS = "id, customer_id, status, total_cents, currency, created_at, updated_at, (SELECT s.ticket_number FROM shipments s WHERE s.order_id = orders.id)";

    private final JdbcClient jdbc;
    private final JsonMapper mapper;

    public OrderRepository(JdbcClient jdbc, JsonMapper mapper) {
        this.jdbc = jdbc;
        this.mapper = mapper;
    }

    private static OrderResponse orderRow(java.sql.ResultSet rs, int n) throws java.sql.SQLException {
        return new OrderResponse(rs.getLong(1), rs.getLong(2), rs.getString(3), rs.getLong(4), rs.getString(5),
                rs.getObject(6, OffsetDateTime.class), rs.getObject(7, OffsetDateTime.class), rs.getString(8));
    }

    // ---- identité du client commercial -----------------------------------------------------------------------
    /** Un client connecté n'est QUE le client commercial lié à (iss, sub) de son jeton. */
    public Optional<Long> linkedCustomerId(String issuer, String subject) {
        return jdbc.sql("SELECT id FROM customers WHERE auth_issuer = ? AND auth_subject = ?").params(issuer, subject).query(Long.class).optional();
    }

    public boolean customerExists(long customerId) {
        return jdbc.sql("SELECT count(*) FROM customers WHERE id = ?").param(customerId).query(Integer.class).single() > 0;
    }

    // ---- création --------------------------------------------------------------------------------------------
    public long insertOrder(long customerId, long totalCents) {
        return jdbc.sql("INSERT INTO orders (customer_id, total_cents, currency) VALUES (?, ?, 'EUR') RETURNING id")
                .params(customerId, totalCents).query(Long.class).single();
    }

    public void insertItem(long orderId, int productId, String sku, String name, int quantity, long unitPriceCents, long listUnitPriceCents, int discountPercent) {
        jdbc.sql("""
                        INSERT INTO order_items (order_id, product_id, product_sku, product_name, quantity, unit_price_cents, list_unit_price_cents, discount_percent)
                        VALUES (?, ?, ?, ?, ?, ?, ?, ?)""")
                .params(orderId, productId, sku, name, quantity, unitPriceCents, listUnitPriceCents, discountPercent).update();
    }

    public void insertHistory(long orderId, String from, String to, String actor, String correlationId) {
        jdbc.sql("INSERT INTO order_status_history (order_id, from_status, to_status, actor, correlation_id) VALUES (?, ?, ?, ?, ?)")
                .params(orderId, from, to, actor, correlationId).update();
    }

    // ---- lecture ---------------------------------------------------------------------------------------------
    public Optional<OrderResponse> find(long id) {
        return jdbc.sql("SELECT " + ORDER_COLS + " FROM orders WHERE id = ?").param(id).query(OrderRepository::orderRow).optional();
    }

    public List<OrderLineResponse> items(long orderId) {
        return jdbc.sql("""
                        SELECT product_id, product_sku, product_name, quantity, unit_price_cents, line_total_cents,
                               coalesce(list_unit_price_cents, unit_price_cents), discount_percent
                        FROM order_items WHERE order_id = ? ORDER BY product_id""")
                .param(orderId).query((rs, n) -> new OrderLineResponse(rs.getInt(1), rs.getString(2), rs.getString(3), rs.getInt(4), rs.getLong(5), rs.getLong(6),
                        rs.getLong(7), rs.getInt(8))).list();
    }

    /** Lignes à réserver : {product_id, quantity}. */
    public List<Map<String, Object>> reservationItems(long orderId) {
        return jdbc.sql("SELECT product_id, quantity FROM order_items WHERE order_id = ? ORDER BY product_id").param(orderId)
                .query((rs, n) -> Map.<String, Object>of("product_id", rs.getInt(1), "quantity", rs.getInt(2))).list();
    }

    public List<OrderHistoryResponse> history(long orderId) {
        return jdbc.sql("SELECT from_status, to_status, changed_at FROM order_status_history WHERE order_id = ? ORDER BY changed_at, id")
                .param(orderId).query((rs, n) -> new OrderHistoryResponse(rs.getString(1), rs.getString(2), rs.getObject(3, OffsetDateTime.class))).list();
    }

    public Optional<SagaResponse> sagaView(long orderId) {
        return jdbc.sql("SELECT state, next_action, last_error, attempt_count, reservation_id, payment_id, steps_completed::text FROM saga_instances WHERE order_id = ?")
                .param(orderId).query((rs, n) -> new SagaResponse(rs.getString(1), rs.getString(2), rs.getString(3), rs.getInt(4), rs.getObject(5, UUID.class),
                        rs.getObject(6, UUID.class), steps(rs.getString(7)))).optional();
    }

    @SuppressWarnings("unchecked")
    private List<String> steps(String json) {
        return mapper.readValue(json, List.class);
    }

    /**
     * Page de commandes. `customerId` restreint aux commandes d'un client (null = personnel : toutes). `orderBy` est un fragment SQL
     * issu d'une liste blanche fixée par la couche services (jamais une valeur du client).
     */
    public OrderPageResponse page(Long customerId, String status, OffsetDateTime from, OffsetDateTime to, String orderBy, int page, int pageSize) {
        StringBuilder where = new StringBuilder(" WHERE 1=1");
        List<Object> p = new ArrayList<>();
        if (customerId != null) { where.append(" AND customer_id = ?"); p.add(customerId); }
        if (status != null) { where.append(" AND status = ?"); p.add(status); }
        if (from != null) { where.append(" AND created_at >= ?"); p.add(from); }
        if (to != null) { where.append(" AND created_at < ?"); p.add(to); }
        long total = jdbc.sql("SELECT count(*) FROM orders" + where).params(p).query(Long.class).single();
        List<Object> p2 = new ArrayList<>(p);
        p2.add(pageSize);
        p2.add((long) (page - 1) * pageSize);
        List<OrderResponse> items = jdbc.sql("SELECT " + ORDER_COLS + " FROM orders" + where
                + " ORDER BY " + orderBy + " LIMIT ? OFFSET ?").params(p2).query(OrderRepository::orderRow).list();
        return new OrderPageResponse(items, total, page, pageSize);
    }

    // ---- statut ----------------------------------------------------------------------------------------------
    /** Verrouille la ligne de commande et renvoie son statut courant. */
    public String statusForUpdate(long orderId) {
        return jdbc.sql("SELECT status FROM orders WHERE id = ? FOR UPDATE").param(orderId).query(String.class).single();
    }

    public String status(long orderId) {
        return jdbc.sql("SELECT status FROM orders WHERE id = ?").param(orderId).query(String.class).single();
    }

    /** Transition conditionnelle (la base refuse aussi toute transition interdite) ; renvoie le nombre de lignes modifiées. */
    public int updateStatus(long orderId, String to, String expectedFrom) {
        return jdbc.sql("UPDATE orders SET status = ?, version = version + 1 WHERE id = ? AND status = ?").params(to, orderId, expectedFrom).update();
    }

    // ---- diagnostic ------------------------------------------------------------------------------------------
    public List<Map<String, Object>> openSagas() {
        return jdbc.sql("SELECT order_id, state, next_action, last_error, attempt_count FROM saga_instances WHERE state NOT IN ('COMPLETED','COMPENSATED','FAILED') ORDER BY updated_at DESC LIMIT 100")
                .query((rs, n) -> {
                    Map<String, Object> m = new LinkedHashMap<>();
                    m.put("order_id", rs.getLong(1));
                    m.put("state", rs.getString(2));
                    m.put("next_action", rs.getString(3));
                    m.put("last_error", rs.getString(4));
                    m.put("attempts", rs.getInt(5));
                    return m;
                }).list();
    }
}
