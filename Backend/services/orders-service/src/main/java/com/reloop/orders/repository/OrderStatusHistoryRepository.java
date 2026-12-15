package com.reloop.orders.repository;

import java.util.List;

import com.reloop.orders.dto.OrderHistoryResponse;
import com.reloop.orders.entity.OrderStatusHistory;
import org.springframework.data.jpa.repository.JpaRepository;
import org.springframework.data.jpa.repository.Query;
import org.springframework.data.repository.query.Param;

/** Historique des statuts d'une commande (ajout seulement). */
public interface OrderStatusHistoryRepository extends JpaRepository<OrderStatusHistory, Long> {

    @Query("SELECT new com.reloop.orders.dto.OrderHistoryResponse(h.fromStatus, h.toStatus, h.changedAt) FROM OrderStatusHistory h WHERE h.order.id = :orderId ORDER BY h.changedAt, h.id")
    List<OrderHistoryResponse> historyOf(@Param("orderId") long orderId);
}
