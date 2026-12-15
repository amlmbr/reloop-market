package com.reloop.orders.entity;

import java.time.OffsetDateTime;
import java.util.UUID;

import jakarta.persistence.Column;
import jakarta.persistence.Entity;
import jakarta.persistence.FetchType;
import jakarta.persistence.Id;
import jakarta.persistence.JoinColumn;
import jakarta.persistence.OneToOne;
import jakarta.persistence.Table;
import lombok.AccessLevel;
import lombok.Getter;
import lombok.NoArgsConstructor;
import org.hibernate.annotations.JdbcTypeCode;
import org.hibernate.type.SqlTypes;

/**
 * État persistant de la saga d'une commande (une ligne par commande). `reservation_id` et `payment_id` sont des identifiants EXTERNES (stock-service, payment-service).
 * Cette entité sert à LIRE : toutes les écritures sont des UPDATE « compare-and-set » sur la version lue (SagaRepository), qui désignent un exécutant unique quand une
 * requête répétée et le réconciliateur avancent la même saga, et dont les échéances sont calculées avec l'horloge de la base (une seule horloge pour toutes les instances).
 */
@Entity
@Table(name = "saga_instances")
@Getter
@NoArgsConstructor(access = AccessLevel.PROTECTED)
public class SagaInstance {
    @Id
    @Column(name = "id")
    private UUID id;

    @OneToOne(fetch = FetchType.LAZY, optional = false)
    @JoinColumn(name = "order_id", nullable = false, updatable = false, unique = true)
    private Order order;

    @Column(name = "state", nullable = false)
    private String state;

    /** Étapes terminées : tableau JSON (jsonb). */
    @JdbcTypeCode(SqlTypes.JSON)
    @Column(name = "steps_completed", nullable = false, columnDefinition = "jsonb")
    private String stepsCompleted;

    @Column(name = "reservation_id")
    private UUID reservationId;

    @Column(name = "payment_id")
    private UUID paymentId;

    @Column(name = "last_error")
    private String lastError;

    @Column(name = "attempt_count", nullable = false)
    private int attemptCount;

    @Column(name = "next_action")
    private String nextAction;

    @Column(name = "next_action_at")
    private OffsetDateTime nextActionAt;

    @Column(name = "version", nullable = false)
    private long version;

    /** Tenu par le déclencheur touch_updated_at ; lecture seule (tri du diagnostic). */
    @Column(name = "updated_at", insertable = false, updatable = false)
    private OffsetDateTime updatedAt;
}
