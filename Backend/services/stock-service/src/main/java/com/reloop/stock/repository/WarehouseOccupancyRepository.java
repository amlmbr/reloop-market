package com.reloop.stock.repository;

import java.util.List;
import java.util.Optional;

import com.reloop.stock.entity.WarehouseOccupancy;
import org.springframework.data.jpa.repository.JpaRepository;
import org.springframework.data.jpa.repository.Query;
import org.springframework.data.repository.query.Param;

/** Lecture de la vue warehouse_occupancy (taux de remplissage, saturation). */
public interface WarehouseOccupancyRepository extends JpaRepository<WarehouseOccupancy, Long> {

    List<WarehouseOccupancy> findAllByOrderByWarehouseIdAsc();

    /**
     * Capacité et unités physiquement présentes, lues dans la transaction du mouvement : la MÊME mesure que la vue `warehouse_occupancy`. Projection (pas de findById) :
     * l'occupation change à chaque mouvement d'une même transaction, un cache de session renverrait une valeur périmée.
     */
    @Query("SELECT o.capacityUnits AS capacityUnits, o.usedUnits AS usedUnits FROM WarehouseOccupancy o WHERE o.warehouseId = :warehouseId")
    Optional<Occupancy> occupancy(@Param("warehouseId") long warehouseId);

    interface Occupancy {
        int getCapacityUnits();
        long getUsedUnits();
    }
}
