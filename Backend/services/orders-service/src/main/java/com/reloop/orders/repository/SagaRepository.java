package com.reloop.orders.repository;

import java.util.List;
import java.util.Optional;
import java.util.UUID;

import com.reloop.orders.entity.SagaInstance;
import org.springframework.data.domain.Pageable;
import org.springframework.data.jpa.repository.JpaRepository;
import org.springframework.data.jpa.repository.Modifying;
import org.springframework.data.jpa.repository.Query;
import org.springframework.data.repository.query.Param;
import org.springframework.transaction.annotation.Transactional;

/**
 * État persistant de la saga de commande. Toutes les ÉCRITURES sont du SQL explicite « compare-and-set » : `WHERE version = ?` (un seul exécutant gagne quand une requête
 * répétée et le réconciliateur avancent la même saga) et échéances calculées avec l'horloge de la base (une seule horloge pour toutes les instances du service).
 */
public interface SagaRepository extends JpaRepository<SagaInstance, UUID> {
    String VIEW = "SELECT s.id AS id, s.order.id AS orderId, s.state AS state, s.stepsCompleted AS stepsCompleted, s.reservationId AS reservationId, s.paymentId AS paymentId, "
            + "s.lastError AS lastError, s.nextAction AS nextAction, s.attemptCount AS attemptCount, s.order.customer.id AS customerId, s.order.totalCents AS totalCents, "
            + "s.order.currency AS currency, s.version AS version FROM SagaInstance s WHERE s.order.id = :orderId";

    @Query(VIEW)
    Optional<SagaView> findView(@Param("orderId") long orderId);

    @Query("SELECT s.reservationId FROM SagaInstance s WHERE s.order.id = :orderId")
    Optional<UUID> findReservationId(@Param("orderId") long orderId);

    /** Vrai si la saga est terminée ou si son bail de reprise est échu (exécutant disparu). */
    @Query("SELECT CASE WHEN (s.state IN ('COMPLETED','COMPENSATED','FAILED','CANCELLED') OR s.nextActionAt IS NULL OR s.nextActionAt <= CURRENT_TIMESTAMP) THEN true ELSE false END "
            + "FROM SagaInstance s WHERE s.order.id = :orderId")
    Optional<Boolean> isAbandoned(@Param("orderId") long orderId);

    /** Crée la saga d'une commande (état STARTED, reprise de sécurité à +60 s sur l'horloge de la base). `stepsJson` : étapes initiales (tableau JSON). */
    @Transactional
    @Modifying(flushAutomatically = true)
    @Query(value = "INSERT INTO saga_instances (id, order_id, state, steps_completed, next_action, next_action_at) "
            + "VALUES (:id, :orderId, 'STARTED', CAST(:steps AS jsonb), 'ADVANCE', now() + interval '60 seconds')", nativeQuery = true)
    int start(@Param("id") UUID id, @Param("orderId") long orderId, @Param("steps") String stepsJson);

    /**
     * Enregistre un nouvel état si la version lue est toujours la bonne ; renvoie le nombre de lignes modifiées (0 = un autre exécutant est passé avant).
     * Sans action suivante (nextAction nul), la reprise planifiée est effacée.
     */
    @Transactional
    @Modifying(flushAutomatically = true)
    @Query(value = """
            UPDATE saga_instances SET state = :state, steps_completed = CAST(:steps AS jsonb), reservation_id = :reservationId, payment_id = :paymentId, last_error = :error,
                   attempt_count = :attempts, next_action = :nextAction,
                   next_action_at = CASE WHEN CAST(:nextAction AS text) IS NULL THEN NULL ELSE now() + make_interval(secs => :delaySeconds) END,
                   version = version + 1
            WHERE id = :id AND version = :version""", nativeQuery = true)
    int compareAndSet(@Param("id") UUID id, @Param("version") long version, @Param("state") String state, @Param("steps") String stepsJson,
                      @Param("reservationId") UUID reservationId, @Param("paymentId") UUID paymentId, @Param("error") String error, @Param("attempts") int attempts,
                      @Param("nextAction") String nextAction, @Param("delaySeconds") double delaySeconds);

    /** Rouvre la saga d'une commande payée pour l'annuler (remboursement puis libération du stock) ; 0 si elle n'est pas à l'état COMPLETED. */
    @Transactional
    @Modifying(flushAutomatically = true)
    @Query(value = """
            UPDATE saga_instances SET state = 'CANCELLING', steps_completed = steps_completed || '["CANCEL_REQUESTED"]'::jsonb, attempt_count = 0, last_error = NULL,
                   next_action = 'ADVANCE', next_action_at = now() + interval '30 seconds', version = version + 1
            WHERE order_id = :orderId AND state = 'COMPLETED'""", nativeQuery = true)
    int startCancellation(@Param("orderId") long orderId);

    // ---- réconciliateur --------------------------------------------------------------------------------------
    /** Commandes dont une action de saga est planifiée et échue, la plus ancienne d'abord (pagination : 10 au plus). */
    @Query("SELECT s.order.id FROM SagaInstance s WHERE s.nextAction IS NOT NULL AND s.nextActionAt <= CURRENT_TIMESTAMP ORDER BY s.nextActionAt")
    List<Long> findDueOrderIds(Pageable limit);

    /** Bail de 30 s : un seul exécutant reprend la saga ; 1 = ce passage a obtenu le bail. */
    @Transactional
    @Modifying(flushAutomatically = true)
    @Query(value = "UPDATE saga_instances SET next_action_at = now() + interval '30 seconds' WHERE order_id = :orderId AND next_action IS NOT NULL AND next_action_at <= now()",
            nativeQuery = true)
    int lease(@Param("orderId") long orderId);

    // ---- diagnostic ------------------------------------------------------------------------------------------
    @Query("SELECT s.order.id AS orderId, s.state AS state, s.nextAction AS nextAction, s.lastError AS lastError, s.attemptCount AS attempts FROM SagaInstance s "
            + "WHERE s.state NOT IN ('COMPLETED','COMPENSATED','FAILED') ORDER BY s.updatedAt DESC")
    List<OpenSaga> findOpen(Pageable limit);

    interface OpenSaga {
        long getOrderId();
        String getState();
        String getNextAction();
        String getLastError();
        int getAttempts();
    }
}
