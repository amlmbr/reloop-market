package com.reloop.orders.repository;

import java.util.Optional;

import com.reloop.orders.entity.Shipment;
import org.springframework.data.jpa.repository.JpaRepository;
import org.springframework.data.jpa.repository.Modifying;
import org.springframework.data.jpa.repository.Query;
import org.springframework.data.repository.query.Param;
import org.springframework.transaction.annotation.Transactional;

/**
 * Envoi d'une commande payée, côté COMMANDE : ticket, prise en charge, livraison, annulation. Chaque transition est un UPDATE conditionnel à l'état attendu : le nombre de
 * lignes modifiées désigne le gagnant. Le ticket naît par `INSERT … SELECT … ON CONFLICT DO NOTHING` (SQL explicite : une commande n'a jamais deux tickets, une collision de
 * numéro ne fait pas échouer la transaction).
 */
public interface ShipmentRepository extends JpaRepository<Shipment, Long> {

    @Query("SELECT s.order.id AS orderId, s.ticketNumber AS ticketNumber, s.carrier AS carrier, s.status AS status, s.issuedAt AS issuedAt, s.pickedUpAt AS pickedUpAt, "
            + "s.deliveredAt AS deliveredAt, s.cancelReasonCode AS cancelReasonCode, s.cancelReasonText AS cancelReasonText, s.cancelRequestedBy AS cancelRequestedBy, "
            + "s.cancelRequestedAt AS cancelRequestedAt, s.cancelledAt AS cancelledAt FROM Shipment s WHERE s.order.id = :orderId")
    Optional<ShipmentSummary> findSummary(@Param("orderId") long orderId);

    @Query("SELECT s.cancelReasonCode FROM Shipment s WHERE s.order.id = :orderId")
    Optional<String> findCancelReasonCode(@Param("orderId") long orderId);

    @Query("SELECT COUNT(s) > 0 FROM Shipment s WHERE s.order.id = :orderId")
    boolean existsForOrder(@Param("orderId") long orderId);

    /** Émet le ticket d'une commande qui vient d'être payée ; 0 si elle en a déjà un ou si le numéro est déjà pris. */
    @Transactional
    @Modifying(flushAutomatically = true)
    @Query(value = """
            INSERT INTO shipments (order_id, ticket_number)
            SELECT :orderId, :ticket WHERE NOT EXISTS (SELECT 1 FROM shipments WHERE order_id = :orderId)
            ON CONFLICT (ticket_number) DO NOTHING""", nativeQuery = true)
    int issueTicket(@Param("orderId") long orderId, @Param("ticket") String ticket);

    @Transactional
    @Modifying(flushAutomatically = true)
    @Query(value = """
            INSERT INTO shipment_lines (shipment_id, order_item_id, quantity)
            SELECT s.id, i.id, i.quantity FROM shipments s JOIN order_items i ON i.order_id = s.order_id WHERE s.order_id = :orderId
            ON CONFLICT DO NOTHING""", nativeQuery = true)
    int issueLines(@Param("orderId") long orderId);

    @Transactional
    @Modifying(flushAutomatically = true)
    @Query("UPDATE Shipment s SET s.status = 'PICKED_UP', s.pickedUpAt = CURRENT_TIMESTAMP, s.version = s.version + 1 "
            + "WHERE s.order.id = :orderId AND s.status IN ('TICKET_ISSUED','READY','ASSIGNED')")
    int markPickedUp(@Param("orderId") long orderId);

    @Transactional
    @Modifying(flushAutomatically = true)
    @Query("UPDATE Shipment s SET s.status = 'DELIVERED', s.deliveredAt = CURRENT_TIMESTAMP, s.version = s.version + 1 WHERE s.order.id = :orderId AND s.status IN ('PICKED_UP','IN_DELIVERY')")
    int markDelivered(@Param("orderId") long orderId);

    /** Enregistre la demande d'annulation et son motif (une seule fois, et seulement avant la prise en charge). */
    @Transactional
    @Modifying(flushAutomatically = true)
    @Query("UPDATE Shipment s SET s.cancelReasonCode = :code, s.cancelReasonText = :text, s.cancelRequestedBy = :actor, s.cancelRequestedAt = CURRENT_TIMESTAMP "
            + "WHERE s.order.id = :orderId AND s.status IN ('TICKET_ISSUED','READY','ASSIGNED') AND s.cancelRequestedAt IS NULL")
    int requestCancel(@Param("orderId") long orderId, @Param("code") String code, @Param("text") String text, @Param("actor") String actor);

    @Transactional
    @Modifying(flushAutomatically = true)
    @Query("UPDATE Shipment s SET s.status = 'CANCELLED', s.cancelledAt = CURRENT_TIMESTAMP, s.version = s.version + 1 "
            + "WHERE s.order.id = :orderId AND s.status IN ('TICKET_ISSUED','READY','ASSIGNED') AND s.cancelRequestedAt IS NOT NULL")
    int completeCancel(@Param("orderId") long orderId);
}
