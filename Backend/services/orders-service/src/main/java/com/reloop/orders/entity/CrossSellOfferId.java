package com.reloop.orders.entity;

import java.io.Serializable;

import lombok.AccessLevel;
import lombok.EqualsAndHashCode;
import lombok.Getter;
import lombok.NoArgsConstructor;

/** Clé de cross_sell_offers : (produit déclencheur, produit remisé), deux identifiants EXTERNES du catalogue. */
@Getter
@EqualsAndHashCode
@NoArgsConstructor(access = AccessLevel.PROTECTED)
public class CrossSellOfferId implements Serializable {
    private int triggerProductId;
    private int offeredProductId;

    public CrossSellOfferId(int triggerProductId, int offeredProductId) {
        this.triggerProductId = triggerProductId;
        this.offeredProductId = offeredProductId;
    }
}
