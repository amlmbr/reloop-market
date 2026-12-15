package com.reloop.orders.entity;

import jakarta.persistence.Column;
import jakarta.persistence.Entity;
import jakarta.persistence.FetchType;
import jakarta.persistence.Id;
import jakarta.persistence.IdClass;
import jakarta.persistence.JoinColumn;
import jakarta.persistence.ManyToOne;
import jakarta.persistence.Table;
import lombok.AccessLevel;
import lombok.Getter;
import lombok.NoArgsConstructor;

/** Ligne d'un envoi : quantité à livrer et quantité livrée d'une ligne de commande (jamais au-delà : CHECK en base). */
@Entity
@Table(name = "shipment_lines")
@IdClass(ShipmentLineId.class)
@Getter
@NoArgsConstructor(access = AccessLevel.PROTECTED)
public class ShipmentLine {
    @Id
    @ManyToOne(fetch = FetchType.LAZY, optional = false)
    @JoinColumn(name = "shipment_id", nullable = false)
    private Shipment shipment;

    @Id
    @ManyToOne(fetch = FetchType.LAZY, optional = false)
    @JoinColumn(name = "order_item_id", nullable = false)
    private OrderItem orderItem;

    @Column(name = "quantity", nullable = false, updatable = false)
    private int quantity;

    @Column(name = "delivered_quantity", nullable = false)
    private int deliveredQuantity;
}
