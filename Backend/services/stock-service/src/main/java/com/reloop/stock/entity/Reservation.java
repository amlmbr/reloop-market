package com.reloop.stock.entity;

import java.time.OffsetDateTime;
import java.util.ArrayList;
import java.util.List;
import java.util.UUID;

import jakarta.persistence.CascadeType;
import jakarta.persistence.Column;
import jakarta.persistence.Entity;
import jakarta.persistence.FetchType;
import jakarta.persistence.Id;
import jakarta.persistence.OneToMany;
import jakarta.persistence.OrderBy;
import jakarta.persistence.Table;
import jakarta.persistence.Version;
import lombok.AccessLevel;
import lombok.EqualsAndHashCode;
import lombok.Getter;
import lombok.NoArgsConstructor;
import org.hibernate.annotations.Generated;
import org.hibernate.generator.EventType;

/**
 * Réservation de stock : appartient à UNE commande (order_id, identifiant EXTERNE vers orders-service) OU à UNE réparation (repair_id, externe vers repairs-service),
 * jamais aux deux (CHECK en base). Racine d'agrégat de ses lignes (cascade PERSIST). Les TRANSITIONS d'état ne passent pas par cette entité : ce sont des UPDATE
 * conditionnels au statut courant (ReservationRepository), seuls capables de désigner un gagnant unique entre deux appels concurrents (confirmer / libérer / consommer).
 */
@Entity
@Table(name = "reservations")
@Getter
@NoArgsConstructor(access = AccessLevel.PROTECTED)
@EqualsAndHashCode(onlyExplicitlyIncluded = true)
public class Reservation {
    @Id
    @EqualsAndHashCode.Include
    private UUID id;

    @Column(name = "order_id", updatable = false)
    private Long orderId;

    @Column(name = "repair_id", updatable = false)
    private UUID repairId;

    @Column(name = "idempotency_ref", nullable = false, updatable = false)
    private String idempotencyRef;

    @Column(name = "status", nullable = false)
    private String status;

    @Column(name = "expires_at")
    private OffsetDateTime expiresAt;

    @Column(name = "release_reason")
    private String releaseReason;

    @Column(name = "confirmed_at")
    private OffsetDateTime confirmedAt;

    @Column(name = "released_at")
    private OffsetDateTime releasedAt;

    @Column(name = "consumed_at")
    private OffsetDateTime consumedAt;

    @Version
    @Column(name = "version", nullable = false)
    private Long version;

    /** Posée par la base (DEFAULT now()) ; sert au tri de la liste. */
    @Generated(event = EventType.INSERT)
    @Column(name = "created_at", insertable = false, updatable = false)
    private OffsetDateTime createdAt;

    @OneToMany(mappedBy = "reservation", fetch = FetchType.LAZY, cascade = CascadeType.PERSIST)
    @OrderBy("productId ASC, warehouseId ASC")
    private List<ReservationItem> items = new ArrayList<>();

    private Reservation(Long orderId, UUID repairId, String idempotencyRef, OffsetDateTime expiresAt) {
        this.id = UUID.randomUUID();
        this.orderId = orderId;
        this.repairId = repairId;
        this.idempotencyRef = idempotencyRef;
        this.status = "ACTIVE";
        this.expiresAt = expiresAt;
    }

    public static Reservation forOrder(long orderId, String idempotencyRef, OffsetDateTime expiresAt) {
        return new Reservation(orderId, null, idempotencyRef, expiresAt);
    }

    public static Reservation forRepair(UUID repairId, String idempotencyRef, OffsetDateTime expiresAt) {
        return new Reservation(null, repairId, idempotencyRef, expiresAt);
    }

    public ReservationItem addItem(int productId, long warehouseId, long quantity) {
        ReservationItem item = new ReservationItem(this, productId, warehouseId, (int) quantity);
        items.add(item);
        return item;
    }
}
