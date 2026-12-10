package com.reloop.orders.repository;

import java.time.OffsetDateTime;
import java.util.ArrayList;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;
import java.util.Optional;

import com.reloop.orders.dto.DeliveryDetailResponse;
import com.reloop.orders.dto.DeliveryResponse;
import com.reloop.orders.dto.ShipmentResponse.TrackingEvent;
import org.springframework.jdbc.core.simple.JdbcClient;
import org.springframework.stereotype.Repository;

/** Accès SQL à la livraison : liste filtrée, compteurs, détail, transitions gardées par l'état attendu, événements et incidents. Transactions ouvertes par les services. */
@Repository
public class DeliveryRepository {
    private static final String SELECT = """
            SELECT s.id, s.order_id, s.ticket_number, s.status, o.status, s.courier_id, c.display_name, cu.company_name, cu.city, cu.postal_code, left(cu.postal_code, 2),
                   (SELECT coalesce(sum(l.quantity), 0) FROM shipment_lines l WHERE l.shipment_id = s.id), s.attempts, s.issued_at, s.ready_at, s.assigned_at,
                   s.picked_up_at, s.in_delivery_at, s.delivered_at, s.version
            FROM shipments s JOIN orders o ON o.id = s.order_id JOIN customers cu ON cu.id = o.customer_id LEFT JOIN couriers c ON c.id = s.courier_id""";
    private static final List<String> STATES = List.of("TICKET_ISSUED", "READY", "ASSIGNED", "PICKED_UP", "IN_DELIVERY", "DELIVERED", "FAILED_ATTEMPT", "RETURNING", "RETURNED", "CANCELLED");

    private final JdbcClient jdbc;

    public DeliveryRepository(JdbcClient jdbc) {
        this.jdbc = jdbc;
    }

    private static DeliveryResponse row(java.sql.ResultSet rs, int n) throws java.sql.SQLException {
        long courier = rs.getLong(6);
        Long courierId = rs.wasNull() ? null : courier;
        return new DeliveryResponse(rs.getLong(1), rs.getLong(2), rs.getString(3), rs.getString(4), rs.getString(5), courierId, rs.getString(7), rs.getString(8), rs.getString(9),
                rs.getString(10), rs.getString(11), rs.getInt(12), rs.getInt(13), rs.getObject(14, OffsetDateTime.class), rs.getObject(15, OffsetDateTime.class),
                rs.getObject(16, OffsetDateTime.class), rs.getObject(17, OffsetDateTime.class), rs.getObject(18, OffsetDateTime.class), rs.getObject(19, OffsetDateTime.class), rs.getLong(20));
    }

    public Optional<DeliveryResponse> find(long id) {
        return jdbc.sql(SELECT + " WHERE s.id = ?").param(id).query(DeliveryRepository::row).optional();
    }

    /** Verrouille la livraison pour la durée de la transaction : deux actions simultanées sur la même livraison se sérialisent. */
    public Optional<DeliveryResponse> findForUpdate(long id) {
        jdbc.sql("SELECT id FROM shipments WHERE id = ? FOR UPDATE").param(id).query(Long.class).optional();
        return find(id);
    }

    public Optional<DeliveryResponse> findByOrder(long orderId) {
        return jdbc.sql(SELECT + " WHERE s.order_id = ?").param(orderId).query(DeliveryRepository::row).optional();
    }

    public record Filter(List<String> states, Long courierId, boolean unassigned, String q) {}

    public List<DeliveryResponse> page(Filter f, int page, int pageSize) {
        List<Object> p = new ArrayList<>();
        String where = where(f, p);
        p.add(pageSize);
        p.add((page - 1) * pageSize);
        return jdbc.sql(SELECT + where + " ORDER BY s.issued_at DESC, s.id DESC LIMIT ? OFFSET ?").params(p).query(DeliveryRepository::row).list();
    }

    public long count(Filter f) {
        List<Object> p = new ArrayList<>();
        String where = where(f, p);
        return jdbc.sql("SELECT count(*) FROM shipments s JOIN orders o ON o.id = s.order_id JOIN customers cu ON cu.id = o.customer_id LEFT JOIN couriers c ON c.id = s.courier_id" + where)
                .params(p).query(Long.class).single();
    }

    private static String where(Filter f, List<Object> p) {
        List<String> c = new ArrayList<>();
        if (f.states() != null && !f.states().isEmpty()) {
            c.add("s.status = ANY(?::text[])");
            p.add("{" + String.join(",", f.states()) + "}");
        }
        if (f.courierId() != null) { c.add("s.courier_id = ?"); p.add(f.courierId()); }
        if (f.unassigned()) c.add("s.courier_id IS NULL AND s.status IN ('TICKET_ISSUED','READY')");
        if (f.q() != null && !f.q().isBlank()) {
            String q = f.q().strip();
            c.add("(s.ticket_number ILIKE ? OR cu.company_name ILIKE ? OR cu.city ILIKE ? OR s.order_id::text = ?)");
            p.add("%" + q + "%"); p.add("%" + q + "%"); p.add("%" + q + "%"); p.add(q);
        }
        return c.isEmpty() ? "" : " WHERE " + String.join(" AND ", c);
    }

    /** Compteurs réels par état (tous les états sont présents, même à zéro). */
    public Map<String, Long> counters() {
        Map<String, Long> out = new LinkedHashMap<>();
        for (String s : STATES) out.put(s, 0L);
        jdbc.sql("SELECT status, count(*) FROM shipments GROUP BY status").query((rs, n) -> { out.put(rs.getString(1), rs.getLong(2)); return 0; }).list();
        return out;
    }

    public String addressLine(long orderId) {
        return jdbc.sql("""
                SELECT concat_ws(', ', nullif(cu.address_line1, ''), nullif(concat_ws(' ', cu.postal_code, cu.city), ''), cu.country_code)
                FROM orders o JOIN customers cu ON cu.id = o.customer_id WHERE o.id = ?""").param(orderId).query(String.class).optional().orElse(null);
    }

    public List<DeliveryDetailResponse.Line> lines(long shipmentId) {
        return jdbc.sql("""
                SELECT l.order_item_id, i.product_sku, i.product_name, l.quantity, l.delivered_quantity
                FROM shipment_lines l JOIN order_items i ON i.id = l.order_item_id WHERE l.shipment_id = ? ORDER BY l.order_item_id""").param(shipmentId)
                .query((rs, n) -> new DeliveryDetailResponse.Line(rs.getLong(1), rs.getString(2), rs.getString(3), rs.getInt(4), rs.getInt(5))).list();
    }

    public List<DeliveryDetailResponse.Event> events(long shipmentId) {
        return jdbc.sql("""
                SELECT id, event_type, from_status, to_status, actor, actor_role, courier_id, reason, occurred_at
                FROM shipment_events WHERE shipment_id = ? ORDER BY occurred_at, id""").param(shipmentId)
                .query((rs, n) -> {
                    long c = rs.getLong(7);
                    Long courierId = rs.wasNull() ? null : c;
                    return new DeliveryDetailResponse.Event(rs.getLong(1), rs.getString(2), rs.getString(3), rs.getString(4), rs.getString(5), rs.getString(6), courierId, rs.getString(8),
                            rs.getObject(9, OffsetDateTime.class));
                }).list();
    }

    public List<DeliveryDetailResponse.Incident> incidents(long shipmentId) {
        return jdbc.sql("SELECT id, kind, note, reported_by, created_at FROM delivery_incidents WHERE shipment_id = ? ORDER BY created_at, id").param(shipmentId)
                .query((rs, n) -> new DeliveryDetailResponse.Incident(rs.getLong(1), rs.getString(2), rs.getString(3), rs.getString(4), rs.getObject(5, OffsetDateTime.class))).list();
    }

    /** Étapes ajoutées à la chronologie du CLIENT : jamais le nom du livreur ni son identité ; un échec n'expose que le type d'incident. */
    public List<TrackingEvent> customerEvents(long orderId) {
        return jdbc.sql("""
                SELECT e.event_type, e.occurred_at, e.details->>'kind'
                FROM shipment_events e JOIN shipments s ON s.id = e.shipment_id
                WHERE s.order_id = ? AND e.event_type IN ('READY','ASSIGNED','IN_DELIVERY','FAILED_ATTEMPT','RETURN_STARTED','RETURNED') ORDER BY e.occurred_at, e.id""").param(orderId)
                .query((rs, n) -> new TrackingEvent(rs.getString(1), rs.getObject(2, OffsetDateTime.class), rs.getString(3))).list();
    }

    public Optional<String[]> proof(long shipmentId) {
        return jdbc.sql("SELECT delivered_to, proof_note, return_qc, return_note FROM shipments WHERE id = ?").param(shipmentId)
                .query((rs, n) -> new String[]{rs.getString(1), rs.getString(2), rs.getString(3), rs.getString(4)}).optional();
    }

    // ---- transitions : chacune est gardée par l'état attendu ET la version (un perdant concurrent obtient 0 ligne) ----------------------------------
    public int markReady(long id) {
        return jdbc.sql("UPDATE shipments SET status = 'READY', ready_at = now(), version = version + 1 WHERE id = ? AND status = 'TICKET_ISSUED' AND cancel_requested_at IS NULL").param(id).update();
    }

    public int assign(long id, long courierId) {
        return jdbc.sql("UPDATE shipments SET status = 'ASSIGNED', courier_id = ?, assigned_at = now(), version = version + 1 WHERE id = ? AND status = 'READY' AND courier_id IS NULL")
                .params(courierId, id).update();
    }

    public int reassign(long id, long fromCourier, long toCourier) {
        return jdbc.sql("UPDATE shipments SET courier_id = ?, assigned_at = now(), version = version + 1 WHERE id = ? AND status = 'ASSIGNED' AND courier_id = ?")
                .params(toCourier, id, fromCourier).update();
    }

    public int unassign(long id) {
        return jdbc.sql("UPDATE shipments SET status = 'READY', courier_id = NULL, assigned_at = NULL, version = version + 1 WHERE id = ? AND status = 'ASSIGNED'").param(id).update();
    }

    /** Début de tournée : depuis PICKED_UP, ou nouvelle tentative depuis FAILED_ATTEMPT (plafond contrôlé par le service). */
    public int startDelivery(long id) {
        return jdbc.sql("UPDATE shipments SET status = 'IN_DELIVERY', in_delivery_at = now(), version = version + 1 WHERE id = ? AND status IN ('PICKED_UP','FAILED_ATTEMPT')").param(id).update();
    }

    public int failAttempt(long id) {
        return jdbc.sql("UPDATE shipments SET status = 'FAILED_ATTEMPT', attempts = attempts + 1, version = version + 1 WHERE id = ? AND status = 'IN_DELIVERY' AND attempts < 3").param(id).update();
    }

    public int startReturn(long id) {
        return jdbc.sql("UPDATE shipments SET status = 'RETURNING', return_started_at = now(), version = version + 1 WHERE id = ? AND status IN ('PICKED_UP','FAILED_ATTEMPT')").param(id).update();
    }

    public int receiveReturn(long id, String qc, String note) {
        return jdbc.sql("UPDATE shipments SET status = 'RETURNED', returned_at = now(), return_qc = ?, return_note = ?, version = version + 1 WHERE id = ? AND status = 'RETURNING'")
                .params(qc, note, id).update();
    }

    /** Preuve de livraison : appelée après le passage à DELIVERED (même transaction). */
    public void recordProof(long id, String receivedBy, String note) {
        jdbc.sql("UPDATE shipments SET delivered_to = ?, proof_note = ?, version = version + 1 WHERE id = ?").params(receivedBy, note, id).update();
    }

    public void deliverLine(long shipmentId, long orderItemId, int quantity) {
        jdbc.sql("UPDATE shipment_lines SET delivered_quantity = ? WHERE shipment_id = ? AND order_item_id = ?").params(quantity, shipmentId, orderItemId).update();
    }

    public void bumpVersion(long id) {
        jdbc.sql("UPDATE shipments SET version = version + 1 WHERE id = ?").param(id).update();
    }

    /** Événement de livraison (ajout seulement). Retourne false si la clé d'idempotence a déjà été jouée pour cette livraison. */
    public boolean event(long shipmentId, String type, String from, String to, String actor, String role, Long courierId, String reason, String idemKey, String detailsJson, String correlation) {
        return jdbc.sql("""
                INSERT INTO shipment_events (shipment_id, event_type, from_status, to_status, actor, actor_role, courier_id, reason, idem_key, details, correlation_id)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?::jsonb, ?) ON CONFLICT DO NOTHING""")
                .params(shipmentId, type, from, to, actor, role, courierId, reason, idemKey, detailsJson == null ? "{}" : detailsJson, correlation).update() == 1;
    }

    public boolean eventKeyUsed(long shipmentId, String idemKey) {
        return jdbc.sql("SELECT count(*) FROM shipment_events WHERE shipment_id = ? AND idem_key = ?").params(shipmentId, idemKey).query(Integer.class).single() > 0;
    }

    public void incident(long shipmentId, Long courierId, String kind, String note, String reportedBy) {
        jdbc.sql("INSERT INTO delivery_incidents (shipment_id, courier_id, kind, note, reported_by) VALUES (?, ?, ?, ?, ?)").params(shipmentId, courierId, kind, note, reportedBy).update();
    }

    public List<Integer> loads(List<Long> courierIds) {
        List<Integer> out = new ArrayList<>();
        for (Long id : courierIds) out.add(jdbc.sql("SELECT count(*) FROM shipments WHERE courier_id = ? AND status IN ('ASSIGNED','PICKED_UP','IN_DELIVERY','FAILED_ATTEMPT')").param(id).query(Integer.class).single());
        return out;
    }

}
