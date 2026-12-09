package com.reloop.orders.repository;

import java.util.ArrayList;
import java.util.List;
import java.util.UUID;

import com.reloop.orders.entity.SagaInstance;
import org.springframework.jdbc.core.simple.JdbcClient;
import org.springframework.stereotype.Repository;
import tools.jackson.databind.json.JsonMapper;

/** Accès SQL à saga_instances (état persistant de la Saga de commande). Mises à jour protégées par un numéro de version. */
@Repository
public class SagaRepository {
    private final JdbcClient jdbc;
    private final JsonMapper mapper;

    public SagaRepository(JdbcClient jdbc, JsonMapper mapper) {
        this.jdbc = jdbc;
        this.mapper = mapper;
    }

    /** Crée la saga d'une commande (état STARTED, reprise de sécurité à +60 s). `stepsJson` : étapes initiales (tableau JSON). */
    public void insert(UUID id, long orderId, String stepsJson) {
        jdbc.sql("INSERT INTO saga_instances (id, order_id, state, steps_completed, next_action, next_action_at) VALUES (?, ?, 'STARTED', ?::jsonb, 'ADVANCE', now() + interval '60 seconds')")
                .params(id, orderId, stepsJson).update();
    }

    @SuppressWarnings("unchecked")
    public SagaInstance load(long orderId) {
        return jdbc.sql("""
                SELECT s.id, s.state, s.steps_completed::text, s.reservation_id, s.payment_id, s.attempt_count, o.customer_id, o.total_cents, o.currency, s.version
                FROM saga_instances s JOIN orders o ON o.id = s.order_id WHERE s.order_id = ?""").param(orderId)
                .query((rs, n) -> new SagaInstance(rs.getObject(1, UUID.class), orderId, rs.getString(2), new ArrayList<String>(mapper.readValue(rs.getString(3), List.class)),
                        rs.getObject(4, UUID.class), rs.getObject(5, UUID.class), rs.getInt(6), rs.getLong(7), rs.getLong(8), rs.getString(9), rs.getLong(10)))
                .single();
    }

    public UUID reservationIdOf(long orderId) {
        return jdbc.sql("SELECT reservation_id FROM saga_instances WHERE order_id = ?").param(orderId).query(UUID.class).single();
    }

    /** Vrai si la saga est terminée ou si son bail de reprise est échu (exécutant disparu). */
    public boolean abandoned(long orderId) {
        return jdbc.sql("SELECT state IN ('COMPLETED','COMPENSATED','FAILED','CANCELLED') OR next_action_at IS NULL OR next_action_at <= now() FROM saga_instances WHERE order_id = ?")
                .param(orderId).query(Boolean.class).single();
    }

    /**
     * Enregistre un nouvel état si la version lue est toujours la bonne ; renvoie le nombre de lignes modifiées (0 = un autre exécutant est passé avant).
     * Sans action suivante (nextAction null), la reprise planifiée est effacée.
     */
    public int persist(SagaInstance s, String state, List<String> steps, UUID reservationId, UUID paymentId, String error, int attempts,
                       String nextAction, long delaySeconds) {
        return jdbc.sql("""
                UPDATE saga_instances SET state = ?, steps_completed = ?::jsonb, reservation_id = ?, payment_id = ?, last_error = ?,
                       attempt_count = ?, next_action = ?, next_action_at = CASE WHEN ?::text IS NULL THEN NULL ELSE now() + make_interval(secs => ?) END,
                       version = version + 1
                WHERE id = ? AND version = ?""")
                .params(state, mapper.writeValueAsString(steps), reservationId, paymentId, error, attempts, nextAction, nextAction, (double) delaySeconds, s.id(), s.version())
                .update();
    }

    /** Rouvre la saga d'une commande payée pour l'annuler (remboursement puis libération du stock) ; 0 si elle n'est pas à l'état COMPLETED. */
    public int startCancellation(long orderId) {
        return jdbc.sql("""
                UPDATE saga_instances SET state = 'CANCELLING', steps_completed = steps_completed || '["CANCEL_REQUESTED"]'::jsonb, attempt_count = 0, last_error = NULL,
                       next_action = 'ADVANCE', next_action_at = now() + interval '30 seconds', version = version + 1
                WHERE order_id = ? AND state = 'COMPLETED'""").param(orderId).update();
    }

    // ---- réconciliateur --------------------------------------------------------------------------------------
    /** Commandes dont une action de saga est planifiée et échue (10 au plus, la plus ancienne d'abord). */
    public List<Long> dueOrderIds() {
        return jdbc.sql("SELECT order_id FROM saga_instances WHERE next_action IS NOT NULL AND next_action_at <= now() ORDER BY next_action_at LIMIT 10")
                .query(Long.class).list();
    }

    /** Bail de 30 s : un seul exécutant reprend la saga ; renvoie vrai si ce passage a obtenu le bail. */
    public boolean lease(long orderId) {
        return jdbc.sql("UPDATE saga_instances SET next_action_at = now() + interval '30 seconds' WHERE order_id = ? AND next_action IS NOT NULL AND next_action_at <= now()")
                .param(orderId).update() == 1;
    }
}
