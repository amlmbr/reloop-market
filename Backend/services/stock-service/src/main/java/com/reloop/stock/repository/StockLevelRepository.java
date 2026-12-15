package com.reloop.stock.repository;

import java.util.List;

import com.reloop.stock.entity.StockLevel;
import com.reloop.stock.entity.StockLevelId;
import org.springframework.data.jpa.repository.JpaRepository;
import org.springframework.data.jpa.repository.Modifying;
import org.springframework.data.jpa.repository.Query;
import org.springframework.data.repository.query.Param;

/**
 * Écritures du stock (schéma `inventory`, seul propriétaire : stock-service). Chaque écriture est UNE instruction atomique dans la transaction du service :
 * jamais « lire puis save() », qui laisserait passer deux réservations concurrentes sur le même disponible. Les CHECK de la table et le déclencheur de capacité
 * de l'entrepôt restent le dernier garde-fou (une violation remonte en DataIntegrityViolationException).
 */
public interface StockLevelRepository extends JpaRepository<StockLevel, StockLevelId> {

    /** SQL explicite : `INSERT … ON CONFLICT DO UPDATE` crée la ligne ou ajoute la quantité reçue en une seule instruction (JPQL ne sait pas exprimer un upsert). */
    @Modifying(flushAutomatically = true)
    @Query(value = """
            INSERT INTO stock (product_id, warehouse_id, quantity_on_hand) VALUES (:productId, :warehouseId, :quantity)
            ON CONFLICT (product_id, warehouse_id) DO UPDATE
              SET quantity_on_hand = stock.quantity_on_hand + EXCLUDED.quantity_on_hand, version = stock.version + 1""", nativeQuery = true)
    int upsertReceipt(@Param("productId") int productId, @Param("warehouseId") long warehouseId, @Param("quantity") int quantity);

    @Modifying(flushAutomatically = true)
    @Query("UPDATE StockLevel s SET s.reorderThreshold = :threshold, s.version = s.version + 1 WHERE s.productId = :productId AND s.warehouseId = :warehouseId")
    int setReorderThreshold(@Param("productId") int productId, @Param("warehouseId") long warehouseId, @Param("threshold") int threshold);

    @Modifying(flushAutomatically = true)
    @Query("UPDATE StockLevel s SET s.quantityOnHand = s.quantityOnHand + :delta, s.version = s.version + 1 WHERE s.productId = :productId AND s.warehouseId = :warehouseId")
    int addQuantity(@Param("productId") int productId, @Param("warehouseId") long warehouseId, @Param("delta") int delta);

    /**
     * SQL explicite conservé : verrouille les lignes de stock d'une référence (ordre stable par entrepôt : pas d'interblocage entre réservations concurrentes)
     * et renvoie leur disponible. `FOR UPDATE` est écrit tel quel, il ne dépend pas de la traduction du mode de verrou JPA.
     */
    @Query(value = "SELECT warehouse_id AS warehouseId, quantity_on_hand - quantity_reserved AS available FROM stock WHERE product_id = :productId ORDER BY warehouse_id FOR UPDATE",
            nativeQuery = true)
    List<LockedAvailability> lockAvailability(@Param("productId") int productId);

    /** Réserve `quantity` unités SI le disponible le permet ; renvoie le nombre de lignes modifiées (1 = réussi, 0 = un autre a pris le stock entre-temps). */
    @Modifying(flushAutomatically = true)
    @Query("UPDATE StockLevel s SET s.quantityReserved = s.quantityReserved + :quantity, s.version = s.version + 1 "
            + "WHERE s.productId = :productId AND s.warehouseId = :warehouseId AND s.quantityOnHand - s.quantityReserved >= :quantity")
    int reserveQuantity(@Param("quantity") long quantity, @Param("productId") int productId, @Param("warehouseId") long warehouseId);

    @Modifying(flushAutomatically = true)
    @Query("UPDATE StockLevel s SET s.quantityReserved = s.quantityReserved - :quantity, s.version = s.version + 1 WHERE s.productId = :productId AND s.warehouseId = :warehouseId")
    int releaseReserved(@Param("quantity") int quantity, @Param("productId") int productId, @Param("warehouseId") long warehouseId);

    /** Expédition : sort la quantité du physique ET du réservé, ensemble. */
    @Modifying(flushAutomatically = true)
    @Query("UPDATE StockLevel s SET s.quantityOnHand = s.quantityOnHand - :quantity, s.quantityReserved = s.quantityReserved - :quantity, s.version = s.version + 1 "
            + "WHERE s.productId = :productId AND s.warehouseId = :warehouseId")
    int consume(@Param("quantity") int quantity, @Param("productId") int productId, @Param("warehouseId") long warehouseId);

    /** Σ (physique − réservé) par référence, pour les références présentes au stock (projection : lue en base, jamais depuis un cache de session). */
    @Query("SELECT s.productId AS productId, SUM(s.quantityOnHand - s.quantityReserved) AS available FROM StockLevel s WHERE s.productId IN :productIds GROUP BY s.productId")
    List<ProductAvailability> availableByProduct(@Param("productIds") List<Integer> productIds);

    interface LockedAvailability {
        long getWarehouseId();
        long getAvailable();
    }

    interface ProductAvailability {
        int getProductId();
        long getAvailable();
    }
}
