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
import jakarta.persistence.OneToOne;
import jakarta.persistence.Table;
import lombok.AccessLevel;
import lombok.Getter;
import lombok.NoArgsConstructor;

/**
 * Envoi d'une commande payée (un par commande) : ticket, prise en charge, livraison, retour, annulation. Relations LOCALES : commande, livreur, lignes.
 * Les TRANSITIONS sont des UPDATE conditionnels à l'état attendu (DeliveryRepository, ShipmentRepository) : un perdant concurrent obtient 0 ligne.
 * Le ticket naît par `INSERT … SELECT … ON CONFLICT DO NOTHING` (ShipmentRepository#issue) : cette entité sert à LIRE.
 */
@Entity
@Table(name = "shipments")
@Getter
@NoArgsConstructor(access = AccessLevel.PROTECTED)
public class Shipment {
    @Id
    @GeneratedValue(strategy = GenerationType.IDENTITY)
    @Column(name = "id")
    private Long id;

    @OneToOne(fetch = FetchType.LAZY, optional = false)
    @JoinColumn(name = "order_id", nullable = false, updatable = false, unique = true)
    private Order order;

    @Column(name = "ticket_number", nullable = false, updatable = false)
    private String ticketNumber;

    @Column(name = "carrier", nullable = false, updatable = false)
    private String carrier;

    @Column(name = "status", nullable = false)
    private String status;

    @ManyToOne(fetch = FetchType.LAZY)
    @JoinColumn(name = "courier_id")
    private Courier courier;

    @Column(name = "issued_at", insertable = false, updatable = false)
    private OffsetDateTime issuedAt;

    @Column(name = "ready_at")
    private OffsetDateTime readyAt;

    @Column(name = "assigned_at")
    private OffsetDateTime assignedAt;

    @Column(name = "picked_up_at")
    private OffsetDateTime pickedUpAt;

    @Column(name = "in_delivery_at")
    private OffsetDateTime inDeliveryAt;

    @Column(name = "delivered_at")
    private OffsetDateTime deliveredAt;

    @Column(name = "attempts", nullable = false)
    private int attempts;

    @Column(name = "version", nullable = false)
    private long version;

    @Column(name = "return_started_at")
    private OffsetDateTime returnStartedAt;

    @Column(name = "returned_at")
    private OffsetDateTime returnedAt;

    @Column(name = "delivered_to")
    private String deliveredTo;

    @Column(name = "proof_note")
    private String proofNote;

    @Column(name = "return_qc")
    private String returnQc;

    @Column(name = "return_note")
    private String returnNote;

    @Column(name = "cancel_reason_code")
    private String cancelReasonCode;

    @Column(name = "cancel_reason_text")
    private String cancelReasonText;

    @Column(name = "cancel_requested_by")
    private String cancelRequestedBy;

    @Column(name = "cancel_requested_at")
    private OffsetDateTime cancelRequestedAt;

    @Column(name = "cancelled_at")
    private OffsetDateTime cancelledAt;
}
