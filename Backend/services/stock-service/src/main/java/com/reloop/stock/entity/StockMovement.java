package com.reloop.stock.entity;

import java.time.OffsetDateTime;
import java.util.UUID;

import jakarta.persistence.Column;
import jakarta.persistence.Entity;
import jakarta.persistence.GeneratedValue;
import jakarta.persistence.GenerationType;
import jakarta.persistence.Id;
import jakarta.persistence.SequenceGenerator;
import jakarta.persistence.Table;
import lombok.AccessLevel;
import lombok.Getter;
import lombok.NoArgsConstructor;
import org.hibernate.annotations.Generated;
import org.hibernate.generator.EventType;

/**
 * Mouvement du journal (table stock_movements, PARTITIONNÉE par mois sur occurred_at) : des DELTAS, jamais des instantanés ; ajout seulement. L'identifiant vient de la
 * séquence de la base et `occurred_at` de son DEFAULT now() : la clé primaire réelle est (id, occurred_at), l'identifiant seul suffit côté application.
 */
@Entity
@Table(name = "stock_movements")
@Getter
@NoArgsConstructor(access = AccessLevel.PROTECTED)
public class StockMovement {
    @Id
    @GeneratedValue(strategy = GenerationType.SEQUENCE, generator = "stock_movements_id")
    @SequenceGenerator(name = "stock_movements_id", sequenceName = "stock_movements_id_seq", allocationSize = 1)
    @Column(name = "id")
    private Long id;

    @Column(name = "product_id", nullable = false, updatable = false)
    private int productId;

    @Column(name = "warehouse_id", nullable = false, updatable = false)
    private long warehouseId;

    @Column(name = "movement_type", nullable = false, updatable = false)
    private String movementType;

    @Column(name = "quantity_delta", nullable = false, updatable = false)
    private int quantityDelta;

    @Column(name = "reserved_delta", nullable = false, updatable = false)
    private int reservedDelta;

    @Column(name = "reservation_id", updatable = false)
    private UUID reservationId;

    @Column(name = "reference", updatable = false)
    private String reference;

    @Column(name = "correlation_id", updatable = false)
    private String correlationId;

    @Generated(event = EventType.INSERT)
    @Column(name = "occurred_at", insertable = false, updatable = false)
    private OffsetDateTime occurredAt;

    public StockMovement(int productId, long warehouseId, String movementType, int quantityDelta, int reservedDelta, UUID reservationId, String reference,
                         String correlationId) {
        this.productId = productId;
        this.warehouseId = warehouseId;
        this.movementType = movementType;
        this.quantityDelta = quantityDelta;
        this.reservedDelta = reservedDelta;
        this.reservationId = reservationId;
        this.reference = reference;
        this.correlationId = correlationId;
    }
}
