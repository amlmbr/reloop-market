package com.reloop.stock.entity;

import jakarta.persistence.Column;
import jakarta.persistence.Entity;
import jakarta.persistence.Id;
import jakarta.persistence.IdClass;
import jakarta.persistence.Table;
import lombok.AccessLevel;
import lombok.Getter;
import lombok.NoArgsConstructor;

/**
 * Ligne de la table stock : quantités physique et réservée d'une référence dans un entrepôt. `product_id` est un identifiant EXTERNE (catalogue MongoDB) : aucune
 * relation JPA vers le catalogue. Le « disponible » n'est JAMAIS stocké (physique − réservé, calculé par la vue stock_availability).
 * Cette entité n'est jamais modifiée par ses propres setters : toutes les écritures sont des UPDATE conditionnels atomiques de StockLevelRepository
 * (réserver seulement si le disponible suffit, libérer, consommer), qui font respecter les CHECK et le déclencheur de capacité de l'entrepôt.
 */
@Entity
@Table(name = "stock")
@IdClass(StockLevelId.class)
@Getter
@NoArgsConstructor(access = AccessLevel.PROTECTED)
public class StockLevel {
    @Id
    @Column(name = "product_id", nullable = false)
    private int productId;

    @Id
    @Column(name = "warehouse_id", nullable = false)
    private long warehouseId;

    @Column(name = "quantity_on_hand", nullable = false)
    private int quantityOnHand;

    @Column(name = "quantity_reserved", nullable = false)
    private int quantityReserved;

    @Column(name = "reorder_threshold", nullable = false)
    private int reorderThreshold;

    @Column(name = "version", nullable = false)
    private long version;
}
