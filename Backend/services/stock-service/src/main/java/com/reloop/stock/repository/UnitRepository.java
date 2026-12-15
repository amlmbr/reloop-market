package com.reloop.stock.repository;

import java.util.List;
import java.util.Optional;
import java.util.UUID;

import com.reloop.stock.dto.UnitResponse;
import com.reloop.stock.entity.Unit;
import jakarta.persistence.LockModeType;
import org.springframework.data.jpa.repository.JpaRepository;
import org.springframework.data.jpa.repository.JpaSpecificationExecutor;
import org.springframework.data.jpa.repository.Lock;
import org.springframework.data.jpa.repository.Query;
import org.springframework.data.repository.query.Param;

/** Exemplaires traçables. Lecture d'état = projection toujours relue en base ; transition = chargement SOUS VERROU puis méthode métier de l'entité. */
public interface UnitRepository extends JpaRepository<Unit, UUID>, JpaSpecificationExecutor<Unit> {
    String VIEW = "new com.reloop.stock.dto.UnitResponse(u.id, u.productId, u.warehouseId, u.serialNumber, u.status, u.grade, u.origin, u.reservationId, u.installedOn, "
            + "u.receivedAt, u.certifiedAt, u.installedAt)";

    @Query("SELECT " + VIEW + " FROM Unit u WHERE u.id = :id")
    Optional<UnitResponse> findResponse(@Param("id") UUID id);

    /** Lecture sous verrou de ligne (SELECT … FOR NO KEY UPDATE) : deux transitions concurrentes du même exemplaire sont sérialisées. */
    @Lock(LockModeType.PESSIMISTIC_WRITE)
    @Query("SELECT u FROM Unit u WHERE u.id = :id")
    Optional<Unit> lockById(@Param("id") UUID id);

    /**
     * SQL explicite conservé : exemplaires disponibles (IN_STOCK) de plusieurs produits en UNE requête, au plus `perProduct` par produit (fonction de fenêtre
     * row_number), même ordre que la liste paginée.
     */
    @Query(value = """
            SELECT ranked.id, ranked.product_id, ranked.warehouse_id, ranked.serial_number, ranked.status, ranked.grade, ranked.origin, ranked.reservation_id,
                   ranked.installed_on, ranked.received_at, ranked.certified_at, ranked.installed_at, ranked.version
            FROM (SELECT units.*, row_number() OVER (PARTITION BY product_id ORDER BY received_at DESC, serial_number) AS rn
                  FROM units WHERE status = 'IN_STOCK' AND product_id IN (:productIds)) ranked
            WHERE ranked.rn <= :perProduct ORDER BY ranked.product_id, ranked.rn""", nativeQuery = true)
    List<Unit> inStockByProduct(@Param("productIds") List<Integer> productIds, @Param("perProduct") int perProduct);
}
