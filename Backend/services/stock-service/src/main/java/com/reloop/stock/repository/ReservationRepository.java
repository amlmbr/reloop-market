package com.reloop.stock.repository;

import java.util.List;
import java.util.Optional;
import java.util.UUID;

import com.reloop.stock.entity.Reservation;
import org.springframework.data.jpa.repository.JpaRepository;
import org.springframework.data.jpa.repository.JpaSpecificationExecutor;
import org.springframework.data.jpa.repository.Modifying;
import org.springframework.data.jpa.repository.Query;
import org.springframework.data.repository.query.Param;

/**
 * Réservations. Les TRANSITIONS sont des UPDATE conditionnels au statut courant : le nombre de lignes modifiées désigne le gagnant, donc une libération ou une
 * consommation ne s'applique qu'UNE fois, même si l'appel est rejoué ou simultané. Les lectures sont des projections (toujours relues en base).
 */
public interface ReservationRepository extends JpaRepository<Reservation, UUID>, JpaSpecificationExecutor<Reservation> {

    @Query("SELECT r.orderId AS orderId, r.repairId AS repairId, r.status AS status, r.expiresAt AS expiresAt FROM Reservation r WHERE r.id = :id")
    Optional<ReservationHead> findHead(@Param("id") UUID id);

    @Query("SELECT r.repairId FROM Reservation r WHERE r.id = :id")
    Optional<UUID> findRepairId(@Param("id") UUID id);

    @Modifying(flushAutomatically = true)
    @Query("UPDATE Reservation r SET r.status = 'CONFIRMED', r.confirmedAt = CURRENT_TIMESTAMP, r.version = r.version + 1 "
            + "WHERE r.id = :id AND r.status = 'ACTIVE' AND r.expiresAt > CURRENT_TIMESTAMP")
    int confirm(@Param("id") UUID id);

    @Modifying(flushAutomatically = true)
    @Query("UPDATE Reservation r SET r.status = 'RELEASED', r.releasedAt = CURRENT_TIMESTAMP, r.releaseReason = :reason, r.version = r.version + 1 "
            + "WHERE r.id = :id AND r.status IN ('ACTIVE', 'CONFIRMED')")
    int release(@Param("id") UUID id, @Param("reason") String reason);

    @Modifying(flushAutomatically = true)
    @Query("UPDATE Reservation r SET r.status = 'CONSUMED', r.consumedAt = CURRENT_TIMESTAMP, r.version = r.version + 1 WHERE r.id = :id AND r.status = 'CONFIRMED'")
    int consume(@Param("id") UUID id);

    /**
     * SQL explicite conservé : passe à EXPIRED (50 au plus) les réservations ACTIVE échues et renvoie leurs identifiants EN UNE instruction. `FOR UPDATE SKIP LOCKED`
     * laisse à un autre exécutant (autre instance, autre passage du balayeur) celles qu'un premier tient déjà : aucune n'est traitée deux fois, personne n'attend.
     */
    @Query(value = """
            UPDATE reservations SET status = 'EXPIRED', released_at = now(), release_reason = 'EXPIRED', version = version + 1
            WHERE id IN (SELECT id FROM reservations WHERE status = 'ACTIVE' AND expires_at < now() ORDER BY expires_at LIMIT 50 FOR UPDATE SKIP LOCKED)
            RETURNING id""", nativeQuery = true)
    List<UUID> expireDue();
}
