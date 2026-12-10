package com.reloop.orders.repository;

import java.time.OffsetDateTime;
import java.util.Optional;
import java.util.function.Supplier;

import com.reloop.orders.entity.Shipment;
import org.springframework.jdbc.core.simple.JdbcClient;
import org.springframework.stereotype.Repository;

/** Accès SQL à `shipments` (ticket de livraison, prise en charge, livraison, annulation). Les transactions sont ouvertes par la couche services. */
@Repository
public class ShipmentRepository {
    private static final String COLS = "order_id, ticket_number, carrier, status, issued_at, picked_up_at, delivered_at, cancel_reason_code, cancel_reason_text, "
            + "cancel_requested_by, cancel_requested_at, cancelled_at";

    private final JdbcClient jdbc;

    public ShipmentRepository(JdbcClient jdbc) {
        this.jdbc = jdbc;
    }

    private static Shipment row(java.sql.ResultSet rs, int n) throws java.sql.SQLException {
        return new Shipment(rs.getLong(1), rs.getString(2), rs.getString(3), rs.getString(4), rs.getObject(5, OffsetDateTime.class), rs.getObject(6, OffsetDateTime.class),
                rs.getObject(7, OffsetDateTime.class), rs.getString(8), rs.getString(9), rs.getString(10), rs.getObject(11, OffsetDateTime.class), rs.getObject(12, OffsetDateTime.class));
    }

    public Optional<Shipment> find(long orderId) {
        return jdbc.sql("SELECT " + COLS + " FROM shipments WHERE order_id = ?").param(orderId).query(ShipmentRepository::row).optional();
    }

    /**
     * Émet le ticket d'une commande qui vient d'être payée ; sans effet si elle en a déjà un. Une collision de numéro (rarissime) fait tirer un autre numéro :
     * `ON CONFLICT DO NOTHING` évite de faire échouer la transaction.
     */
    public void issue(long orderId, Supplier<String> tickets) {
        for (int attempt = 0; attempt < 8; attempt++) {
            int inserted = jdbc.sql("""
                            INSERT INTO shipments (order_id, ticket_number)
                            SELECT ?, ? WHERE NOT EXISTS (SELECT 1 FROM shipments WHERE order_id = ?)
                            ON CONFLICT (ticket_number) DO NOTHING""").params(orderId, tickets.get(), orderId).update();
            if (inserted == 1) {
                jdbc.sql("""
                        INSERT INTO shipment_lines (shipment_id, order_item_id, quantity)
                        SELECT s.id, i.id, i.quantity FROM shipments s JOIN order_items i ON i.order_id = s.order_id WHERE s.order_id = ?
                        ON CONFLICT DO NOTHING""").param(orderId).update();
                return;
            }
            if (find(orderId).isPresent()) return;
        }
        throw new IllegalStateException("commande " + orderId + " : aucun numéro de ticket libre après 8 tirages");
    }

    public int markPickedUp(long orderId) {
        return jdbc.sql("UPDATE shipments SET status = 'PICKED_UP', picked_up_at = now(), version = version + 1 WHERE order_id = ? AND status IN ('TICKET_ISSUED','READY','ASSIGNED')").param(orderId).update();
    }

    public int markDelivered(long orderId) {
        return jdbc.sql("UPDATE shipments SET status = 'DELIVERED', delivered_at = now(), version = version + 1 WHERE order_id = ? AND status IN ('PICKED_UP','IN_DELIVERY')").param(orderId).update();
    }

    /** Enregistre la demande d'annulation et son motif (une seule fois, et seulement avant la prise en charge). */
    public int requestCancel(long orderId, String code, String text, String actor) {
        return jdbc.sql("""
                UPDATE shipments SET cancel_reason_code = ?, cancel_reason_text = ?, cancel_requested_by = ?, cancel_requested_at = now()
                WHERE order_id = ? AND status IN ('TICKET_ISSUED','READY','ASSIGNED') AND cancel_requested_at IS NULL""").params(code, text, actor, orderId).update();
    }

    public int completeCancel(long orderId) {
        int n = jdbc.sql("UPDATE shipments SET status = 'CANCELLED', cancelled_at = now(), version = version + 1 WHERE order_id = ? AND status IN ('TICKET_ISSUED','READY','ASSIGNED') AND cancel_requested_at IS NOT NULL")
                .param(orderId).update();
        if (n == 1) recordEvent(orderId, "CANCELLED", null, "CANCELLED", "system", "system", null, null);
        return n;
    }

    /** Événement de livraison pour le chemin historique (expédition directe par la logistique) et l'annulation, sans passer par le service de livraison. */
    public void recordEvent(long orderId, String type, String from, String to, String actor, String role, Long courierId, String reason) {
        jdbc.sql("""
                INSERT INTO shipment_events (shipment_id, event_type, from_status, to_status, actor, actor_role, courier_id, reason)
                SELECT s.id, ?, ?, ?, ?, ?, ?, ? FROM shipments s WHERE s.order_id = ?""").params(type, from, to, actor, role, courierId, reason, orderId).update();
    }
}
