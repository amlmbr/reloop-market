package com.reloop.orders.repository;

import java.util.List;
import java.util.Optional;

import com.reloop.orders.dto.OrderResponse;
import com.reloop.orders.entity.Order;
import org.springframework.data.jpa.repository.JpaRepository;
import org.springframework.data.jpa.repository.JpaSpecificationExecutor;
import org.springframework.data.jpa.repository.Modifying;
import org.springframework.data.jpa.repository.Query;
import org.springframework.data.repository.query.Param;
import org.springframework.transaction.annotation.Transactional;

/** Commandes (schéma `orders`). Les transactions sont ouvertes par la couche services. Lectures en projection (relues en base à chaque appel). */
public interface OrderRepository extends JpaRepository<Order, Long>, JpaSpecificationExecutor<Order> {

    @Query("SELECT new com.reloop.orders.dto.OrderResponse(o.id, o.customer.id, o.status, o.totalCents, o.currency, o.createdAt, o.updatedAt, "
            + "(SELECT sh.ticketNumber FROM Shipment sh WHERE sh.order = o)) FROM CustomerOrder o WHERE o.id = :id")
    Optional<OrderResponse> findResponse(@Param("id") long id);

    /** Statut courant (projection : jamais le cache de session, le statut change par UPDATE conditionnel). */
    @Query("SELECT o.status FROM CustomerOrder o WHERE o.id = :id")
    Optional<String> findStatus(@Param("id") long id);

    /** SQL explicite conservé : verrouille la ligne de commande (FOR UPDATE) et renvoie son statut, avant de le changer. */
    @Query(value = "SELECT status FROM orders WHERE id = :id FOR UPDATE", nativeQuery = true)
    Optional<String> lockStatus(@Param("id") long id);

    /** Transition conditionnelle à l'état attendu (la base refuse en plus toute transition interdite) ; renvoie le nombre de lignes modifiées : 1 = ce passage a gagné. */
    @Transactional
    @Modifying(flushAutomatically = true)
    @Query("UPDATE CustomerOrder o SET o.status = :to, o.version = o.version + 1 WHERE o.id = :id AND o.status = :expectedFrom")
    int updateStatus(@Param("id") long id, @Param("to") String to, @Param("expectedFrom") String expectedFrom);

    /** Lignes à réserver : {product_id, quantity}. */
    @Query("SELECT i.productId AS productId, i.quantity AS quantity FROM OrderItem i WHERE i.order.id = :orderId ORDER BY i.productId")
    List<ReservationLine> reservationLines(@Param("orderId") long orderId);

    /** Numéros de ticket des commandes d'une page (une seule requête pour toute la page). */
    @Query("SELECT sh.order.id AS orderId, sh.ticketNumber AS ticketNumber FROM Shipment sh WHERE sh.order.id IN :orderIds")
    List<TicketOfOrder> ticketsOf(@Param("orderIds") List<Long> orderIds);

    interface ReservationLine {
        int getProductId();
        int getQuantity();
    }

    interface TicketOfOrder {
        long getOrderId();
        String getTicketNumber();
    }
}
