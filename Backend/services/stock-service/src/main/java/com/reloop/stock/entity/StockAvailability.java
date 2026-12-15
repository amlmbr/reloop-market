package com.reloop.stock.entity;

import jakarta.persistence.Column;
import jakarta.persistence.Entity;
import jakarta.persistence.Id;
import jakarta.persistence.IdClass;
import jakarta.persistence.Table;
import lombok.AccessLevel;
import lombok.Getter;
import lombok.NoArgsConstructor;
import org.hibernate.annotations.Immutable;

/** Vue SQL stock_availability (lecture seule) : physique, réservé, disponible calculé et drapeau « stock bas ». */
@Entity
@Immutable
@Table(name = "stock_availability")
@IdClass(StockLevelId.class)
@Getter
@NoArgsConstructor(access = AccessLevel.PROTECTED)
public class StockAvailability {
    @Id
    @Column(name = "product_id")
    private int productId;

    @Id
    @Column(name = "warehouse_id")
    private long warehouseId;

    @Column(name = "quantity_on_hand")
    private int quantityOnHand;

    @Column(name = "quantity_reserved")
    private int quantityReserved;

    @Column(name = "quantity_available")
    private int quantityAvailable;

    @Column(name = "reorder_threshold")
    private int reorderThreshold;

    @Column(name = "is_low")
    private boolean low;
}
