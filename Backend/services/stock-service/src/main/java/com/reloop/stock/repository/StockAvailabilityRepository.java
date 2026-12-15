package com.reloop.stock.repository;

import java.util.Optional;

import com.reloop.stock.dto.StockLineResponse;
import com.reloop.stock.entity.StockAvailability;
import com.reloop.stock.entity.StockLevelId;
import org.springframework.data.jpa.repository.JpaRepository;
import org.springframework.data.jpa.repository.JpaSpecificationExecutor;
import org.springframework.data.jpa.repository.Query;
import org.springframework.data.repository.query.Param;

/** Lecture de la vue stock_availability : liste filtrée paginée (Specification) et ligne unique (projection toujours relue en base). */
public interface StockAvailabilityRepository extends JpaRepository<StockAvailability, StockLevelId>, JpaSpecificationExecutor<StockAvailability> {

    @Query("SELECT new com.reloop.stock.dto.StockLineResponse(a.productId, a.warehouseId, a.quantityOnHand, a.quantityReserved, a.quantityAvailable, a.reorderThreshold, a.low) "
            + "FROM StockAvailability a WHERE a.productId = :productId AND a.warehouseId = :warehouseId")
    Optional<StockLineResponse> findLine(@Param("productId") int productId, @Param("warehouseId") long warehouseId);
}
