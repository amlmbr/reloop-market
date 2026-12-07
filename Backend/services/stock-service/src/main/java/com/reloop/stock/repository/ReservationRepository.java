package com.reloop.stock.repository;

import java.time.OffsetDateTime;
import java.util.ArrayList;
import java.util.List;
import java.util.Optional;
import java.util.UUID;

import com.reloop.stock.dto.ReservationItemResponse;
import com.reloop.stock.entity.ReservationHead;
import org.springframework.jdbc.core.simple.JdbcClient;
import org.springframework.stereotype.Repository;

/** Accès SQL aux réservations (tables reservations et reservation_items). Les transitions sont des UPDATE conditionnels sur le statut. */
@Repository
public class ReservationRepository {
    private final JdbcClient jdbc;

    public ReservationRepository(JdbcClient jdbc) { this.jdbc = jdbc; }

    public List<UUID> ids(Long orderId, String status) {
        StringBuilder sql = new StringBuilder("SELECT id FROM reservations WHERE 1=1");
        List<Object> p = new ArrayList<>();
        if (orderId != null) { sql.append(" AND order_id = ?"); p.add(orderId); }
        if (status != null) { sql.append(" AND status = ?"); p.add(status); }
        sql.append(" ORDER BY created_at DESC LIMIT 200");
        return jdbc.sql(sql.toString()).params(p).query(UUID.class).list();
    }

    public Optional<ReservationHead> head(UUID id) {
        return jdbc.sql("SELECT order_id, repair_id, status, expires_at FROM reservations WHERE id = ?").param(id)
                .query((rs, n) -> new ReservationHead(rs.getObject(1, Long.class), rs.getObject(2, UUID.class), rs.getString(3), rs.getObject(4, OffsetDateTime.class)))
                .optional();
    }

    public List<ReservationItemResponse> items(UUID id) {
        return jdbc.sql("SELECT product_id, warehouse_id, quantity FROM reservation_items WHERE reservation_id = ? ORDER BY product_id, warehouse_id").param(id)
                .query((rs, n) -> new ReservationItemResponse(rs.getInt(1), rs.getLong(2), rs.getInt(3))).list();
    }

    public Optional<UUID> repairIdOf(UUID reservationId) {
        return jdbc.sql("SELECT repair_id FROM reservations WHERE id = ?").param(reservationId).query(UUID.class).optional();
    }

    /** Réservation d'une commande. Une violation d'unicité (idempotency_ref, une réservation retenue par commande) remonte en DataIntegrityViolationException. */
    public void insertForOrder(UUID id, long orderId, String idempotencyRef, OffsetDateTime expiresAt) {
        jdbc.sql("INSERT INTO reservations (id, order_id, idempotency_ref, status, expires_at) VALUES (?, ?, ?, 'ACTIVE', ?)")
                .params(id, orderId, idempotencyRef, expiresAt).update();
    }

    /** Réservation d'un exemplaire pour une réparation. */
    public void insertForRepair(UUID id, UUID repairId, String idempotencyRef, OffsetDateTime expiresAt) {
        jdbc.sql("INSERT INTO reservations (id, order_id, repair_id, idempotency_ref, status, expires_at) VALUES (?, NULL, ?, ?, 'ACTIVE', ?)")
                .params(id, repairId, idempotencyRef, expiresAt).update();
    }

    public void insertItem(UUID reservationId, int productId, long warehouseId, long quantity) {
        jdbc.sql("INSERT INTO reservation_items (reservation_id, product_id, warehouse_id, quantity) VALUES (?, ?, ?, ?)")
                .params(reservationId, productId, warehouseId, quantity).update();
    }

    public int confirm(UUID id) {
        return jdbc.sql("""
                UPDATE reservations SET status = 'CONFIRMED', confirmed_at = now(), version = version + 1
                WHERE id = ? AND status = 'ACTIVE' AND expires_at > now()""").param(id).update();
    }

    public int release(UUID id, String reason) {
        return jdbc.sql("""
                UPDATE reservations SET status = 'RELEASED', released_at = now(), release_reason = ?, version = version + 1
                WHERE id = ? AND status IN ('ACTIVE', 'CONFIRMED')""").params(reason, id).update();
    }

    public int consume(UUID id) {
        return jdbc.sql("UPDATE reservations SET status = 'CONSUMED', consumed_at = now(), version = version + 1 WHERE id = ? AND status = 'CONFIRMED'")
                .param(id).update();
    }

    /** Passe à EXPIRED (50 au plus, sans bloquer les autres exécutants) les réservations ACTIVE échues et renvoie leurs identifiants. */
    public List<UUID> expireDue() {
        return jdbc.sql("""
                UPDATE reservations SET status = 'EXPIRED', released_at = now(), release_reason = 'EXPIRED', version = version + 1
                WHERE id IN (SELECT id FROM reservations WHERE status = 'ACTIVE' AND expires_at < now()
                             ORDER BY expires_at LIMIT 50 FOR UPDATE SKIP LOCKED)
                RETURNING id""").query(UUID.class).list();
    }
}
