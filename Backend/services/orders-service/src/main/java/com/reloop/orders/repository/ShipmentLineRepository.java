package com.reloop.orders.repository;

import java.util.List;

import com.reloop.orders.dto.DeliveryDetailResponse;
import com.reloop.orders.entity.ShipmentLine;
import com.reloop.orders.entity.ShipmentLineId;
import org.springframework.data.jpa.repository.JpaRepository;
import org.springframework.data.jpa.repository.Modifying;
import org.springframework.data.jpa.repository.Query;
import org.springframework.data.repository.query.Param;
import org.springframework.transaction.annotation.Transactional;

/** Lignes d'un envoi : quantité à livrer et livrée. */
public interface ShipmentLineRepository extends JpaRepository<ShipmentLine, ShipmentLineId> {

    @Query("SELECT new com.reloop.orders.dto.DeliveryDetailResponse$Line(i.id, i.productSku, i.productName, l.quantity, l.deliveredQuantity) "
            + "FROM ShipmentLine l JOIN l.orderItem i WHERE l.shipment.id = :shipmentId ORDER BY i.id")
    List<DeliveryDetailResponse.Line> linesOf(@Param("shipmentId") long shipmentId);

    @Transactional
    @Modifying(flushAutomatically = true)
    @Query("UPDATE ShipmentLine l SET l.deliveredQuantity = :quantity WHERE l.shipment.id = :shipmentId AND l.orderItem.id = :orderItemId")
    int deliver(@Param("shipmentId") long shipmentId, @Param("orderItemId") long orderItemId, @Param("quantity") int quantity);
}
