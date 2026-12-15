package com.reloop.stock.entity;

import java.io.Serializable;

import lombok.AccessLevel;
import lombok.EqualsAndHashCode;
import lombok.Getter;
import lombok.NoArgsConstructor;

/** Clé de la table stock : (référence du catalogue, entrepôt). */
@Getter
@EqualsAndHashCode
@NoArgsConstructor(access = AccessLevel.PROTECTED)
public class StockLevelId implements Serializable {
    private int productId;
    private long warehouseId;

    public StockLevelId(int productId, long warehouseId) {
        this.productId = productId;
        this.warehouseId = warehouseId;
    }
}
