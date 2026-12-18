package com.reloop.orders.entity;

import jakarta.persistence.Column;
import jakarta.persistence.Entity;
import jakarta.persistence.Id;
import jakarta.persistence.Table;
import java.time.OffsetDateTime;
import lombok.AccessLevel;
import lombok.AllArgsConstructor;
import lombok.Getter;
import lombok.NoArgsConstructor;

/** Dernière position connue du livreur pour un envoi (pas d'historique). */
@Entity
@Table(name = "courier_positions")
@Getter
@NoArgsConstructor(access = AccessLevel.PROTECTED)
@AllArgsConstructor
public class CourierPosition {
    @Id
    @Column(name = "shipment_id")
    private Long shipmentId;

    @Column(name = "latitude", nullable = false)
    private double latitude;

    @Column(name = "longitude", nullable = false)
    private double longitude;

    @Column(name = "accuracy_m")
    private Integer accuracyM;

    @Column(name = "simulated", nullable = false)
    private boolean simulated;

    @Column(name = "recorded_at", nullable = false)
    private OffsetDateTime recordedAt;
}
