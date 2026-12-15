package com.reloop.stock.repository;

import java.time.OffsetDateTime;
import java.util.List;

import com.reloop.stock.entity.StockMovement;
import org.springframework.data.jpa.repository.JpaRepository;
import org.springframework.data.jpa.repository.JpaSpecificationExecutor;
import org.springframework.data.jpa.repository.Query;
import org.springframework.data.repository.query.Param;

/** Journal des mouvements (append-only, table partitionnée par mois). */
public interface StockMovementRepository extends JpaRepository<StockMovement, Long>, JpaSpecificationExecutor<StockMovement> {

    /**
     * SQL explicite conservé : un paquet du flux gRPC, du plus ancien au plus récent, APRÈS le curseur (date, identifiant) et jusqu'à `until`. La comparaison de
     * lignes `(occurred_at, id) > (?, ?)` est celle que sert l'index stock_movements_stream_idx ; pagination par curseur et non par OFFSET (le coût d'un paquet
     * ne grandit pas avec la position, une écriture pendant le flux ne décale rien).
     */
    @Query(value = "SELECT * FROM stock_movements WHERE (occurred_at, id) > (:afterAt, :afterId) AND occurred_at <= :until ORDER BY occurred_at, id LIMIT :limit",
            nativeQuery = true)
    List<StockMovement> streamAfter(@Param("afterAt") OffsetDateTime afterAt, @Param("afterId") long afterId, @Param("until") OffsetDateTime until, @Param("limit") int limit);

    @Query(value = "SELECT * FROM stock_movements WHERE (occurred_at, id) > (:afterAt, :afterId) AND occurred_at <= :until AND movement_type = :type ORDER BY occurred_at, id LIMIT :limit",
            nativeQuery = true)
    List<StockMovement> streamAfterOfType(@Param("afterAt") OffsetDateTime afterAt, @Param("afterId") long afterId, @Param("until") OffsetDateTime until,
                                          @Param("type") String type, @Param("limit") int limit);
}
