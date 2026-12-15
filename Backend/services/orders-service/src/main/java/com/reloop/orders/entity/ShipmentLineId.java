package com.reloop.orders.entity;

import java.io.Serializable;

import lombok.AccessLevel;
import lombok.EqualsAndHashCode;
import lombok.Getter;
import lombok.NoArgsConstructor;

/** Clé de shipment_lines : (envoi, ligne de commande). */
@Getter
@EqualsAndHashCode
@NoArgsConstructor(access = AccessLevel.PROTECTED)
public class ShipmentLineId implements Serializable {
    private Long shipment;
    private Long orderItem;

    public ShipmentLineId(Long shipment, Long orderItem) {
        this.shipment = shipment;
        this.orderItem = orderItem;
    }
}
