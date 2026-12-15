package com.reloop.orders.entity;

import java.time.OffsetDateTime;

import jakarta.persistence.Column;
import jakarta.persistence.Entity;
import jakarta.persistence.FetchType;
import jakarta.persistence.GeneratedValue;
import jakarta.persistence.GenerationType;
import jakarta.persistence.Id;
import jakarta.persistence.JoinColumn;
import jakarta.persistence.ManyToOne;
import jakarta.persistence.Table;
import lombok.AccessLevel;
import lombok.Getter;
import lombok.NoArgsConstructor;
import org.hibernate.annotations.Generated;
import org.hibernate.generator.EventType;

/** Incident déclaré par un livreur pendant une tentative de livraison (ajout seulement). */
@Entity
@Table(name = "delivery_incidents")
@Getter
@NoArgsConstructor(access = AccessLevel.PROTECTED)
public class DeliveryIncident {
    @Id
    @GeneratedValue(strategy = GenerationType.IDENTITY)
    @Column(name = "id")
    private Long id;

    @ManyToOne(fetch = FetchType.LAZY, optional = false)
    @JoinColumn(name = "shipment_id", nullable = false, updatable = false)
    private Shipment shipment;

    @Column(name = "courier_id", updatable = false)
    private Long courierId;

    @Column(name = "kind", nullable = false, updatable = false)
    private String kind;

    @Column(name = "note", updatable = false)
    private String note;

    @Column(name = "reported_by", nullable = false, updatable = false)
    private String reportedBy;

    @Generated(event = EventType.INSERT)
    @Column(name = "created_at", insertable = false, updatable = false)
    private OffsetDateTime createdAt;

    public DeliveryIncident(Shipment shipment, Long courierId, String kind, String note, String reportedBy) {
        this.shipment = shipment;
        this.courierId = courierId;
        this.kind = kind;
        this.note = note;
        this.reportedBy = reportedBy;
    }
}
