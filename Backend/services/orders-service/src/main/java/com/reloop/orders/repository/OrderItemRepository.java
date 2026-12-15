package com.reloop.orders.repository;

import java.util.List;

import com.reloop.orders.dto.OrderLineResponse;
import com.reloop.orders.entity.OrderItem;
import org.springframework.data.jpa.repository.JpaRepository;
import org.springframework.data.jpa.repository.Query;
import org.springframework.data.repository.query.Param;

/** Lignes de commande : lecture en projection ; l'écriture passe par l'agrégat Order (cascade). */
public interface OrderItemRepository extends JpaRepository<OrderItem, Long> {

    @Query("SELECT new com.reloop.orders.dto.OrderLineResponse(i.productId, i.productSku, i.productName, i.quantity, i.unitPriceCents, i.lineTotalCents, "
            + "COALESCE(i.listUnitPriceCents, i.unitPriceCents), i.discountPercent) FROM OrderItem i WHERE i.order.id = :orderId ORDER BY i.productId")
    List<OrderLineResponse> linesOf(@Param("orderId") long orderId);
}
