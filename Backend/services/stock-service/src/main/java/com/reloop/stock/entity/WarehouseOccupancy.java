package com.reloop.stock.entity;

import java.math.BigDecimal;

import jakarta.persistence.Column;
import jakarta.persistence.Entity;
import jakarta.persistence.Id;
import jakarta.persistence.Table;
import lombok.AccessLevel;
import lombok.Getter;
import lombok.NoArgsConstructor;
import org.hibernate.annotations.Immutable;

/** Vue SQL warehouse_occupancy (lecture seule) : capacité, unités présentes, unités réservées, taux de remplissage et statut de saturation. */
@Entity
@Immutable
@Table(name = "warehouse_occupancy")
@Getter
@NoArgsConstructor(access = AccessLevel.PROTECTED)
public class WarehouseOccupancy {
    @Id
    @Column(name = "warehouse_id")
    private long warehouseId;

    @Column(name = "code")
    private String code;

    @Column(name = "name")
    private String name;

    @Column(name = "capacity_units")
    private int capacityUnits;

    @Column(name = "used_units")
    private long usedUnits;

    @Column(name = "reserved_units")
    private long reservedUnits;

    @Column(name = "fill_rate_pct")
    private BigDecimal fillRatePct;

    @Column(name = "status")
    private String status;
}
