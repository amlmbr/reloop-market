package com.reloop.stock.repository;

import java.util.Collection;
import java.util.List;
import java.util.UUID;

import com.reloop.stock.dto.ReservationItemResponse;
import org.springframework.data.jpa.repository.JpaRepository;
import org.springframework.data.jpa.repository.Query;
import org.springframework.data.repository.query.Param;

import com.reloop.stock.entity.ReservationItem;

/** Lignes de réservation : lecture en projection (jamais d'entité chargée, donc jamais de cache périmé). */
public interface ReservationItemRepository extends JpaRepository<ReservationItem, Long> {

    @Query("SELECT new com.reloop.stock.dto.ReservationItemResponse(i.productId, i.warehouseId, i.quantity) FROM ReservationItem i WHERE i.reservation.id = :id "
            + "ORDER BY i.productId, i.warehouseId")
    List<ReservationItemResponse> itemsOf(@Param("id") UUID reservationId);

    /** Les lignes de plusieurs réservations en UNE requête (liste des réservations : évite une requête par réservation). */
    @Query("SELECT i.reservation.id AS reservationId, i.productId AS productId, i.warehouseId AS warehouseId, i.quantity AS quantity FROM ReservationItem i "
            + "WHERE i.reservation.id IN :ids ORDER BY i.productId, i.warehouseId")
    List<ItemOfReservation> itemsOfAll(@Param("ids") Collection<UUID> ids);

    interface ItemOfReservation {
        UUID getReservationId();
        int getProductId();
        long getWarehouseId();
        int getQuantity();
    }
}
